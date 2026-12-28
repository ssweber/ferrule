"""The checks of voltage: a part across a voltage not its own, and a supply whose loads go unchecked."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import replace

from ferrule.checks._common import joined
from ferrule.checks.ratings import class_names
from ferrule.data import nameplate_volts, tolerance, unlisted, with_tolerances
from ferrule.declare import Rail
from ferrule.findings import Finding, Where, finding, site
from ferrule.hints import Code, Hint, New, Words, py_name, spread
from ferrule.model import Model
from ferrule.quantities import TableTolerance, Tolerance, Value, Voltage
from ferrule.view import resistors
from ferrule.volts import Across, Lines, has_lines, points_of, untold, voltages

EXACT = Tolerance(0, 0)
"""What `tolerance=0` states: the part runs on the voltage that it states, and on no other."""


def volts_mismatch(model: Model) -> list[Finding]:
    """Report each part whose own voltage does not hold every voltage that it can get.

    A range holds any voltage inside it, and "vac/dc" holds AC and DC. A
    part with a tolerance must hold the whole swing of its supply (`holds()`).
    A part whose voltage the build can't tell, as behind a resistor, is not reported.

    A maker rates a load for 230 V when the system is called 240 V. So a part
    that states one AC voltage and no tolerance also holds the system voltage
    that the data files pair with it (`nameplate_volts()`).

    A part is a load, or an input such as a PLC's. An input gets the voltage
    between its pin and its common, whichever of the two is the plus.

    Two supplies can feed one part through different contacts. When the part
    holds none of the voltages, it gets one error that names them all. When
    it holds at least one, the result depends on which contacts are closed,
    so the others are only a warning. A brake that puts 24 VDC on a 480 VAC
    motor is right, for example. A part with three or more points can get
    several voltages from one supply at once, and `LoadVolts.misfits()` says
    when that is right.

    A supply whose voltage the build can't tell (`untold()`) may be the right
    one for the part. So the others are then only a warning too, unless the
    part is built for AC and that supply is DC, or the other way around.

    A drive whose `volts_out=` is a range can be set to any voltage in it.
    So a motor is right when its own range, with the tolerance, holds one of
    them (`Across.settable`).

    The build reads an output with three pins as three-phase. When no load
    on all three pins shows that (`Voltages.three_phase`), a wrong voltage
    from it is only a warning.

    The check counts the swing of the supply as well as the tolerance of the
    part. A 230 V motor on 208 V is a real fault in the field, but 208 V is
    only 9.6 % below 230 V, so a tolerance of 10 % alone would pass it.

    The part's own voltage is each voltage that the drawing, the device
    type or the part class states for it, such as one `volts=` for all four
    coils of a relay module. A voltage that the part class states, such as
    `volts = "24vdc"` in the body of `RS4N_DE`, describes the part that the
    declaration names. So its finding points at the declaration and names
    the class. When the declaration writes a voltage keyword that does not
    parse, the class's voltage is not read, because that keyword has a
    finding of its own.

    When the build can't read the tolerances or the nameplate voltages from
    the data files, it skips the check. A type that takes its tolerance from them then has none, so
    the check would report a part whose tolerance holds the voltage across
    it. Without the nameplate voltages, it would report a 230 V heater on
    240 V. The `data-file` error reports the problem.

    A part whose own tolerance doesn't read, such as a `tolerance_of()`
    kind that no table lists or `tolerance=1.5`, has a band that the build
    can't tell. The check widens it to `Tolerance(1, 1)`, the widest that
    reads. A part that fails even then fails under any band, so it is
    reported, with no band in the message and no tolerance in the hint.
    The `rating-value` error reports the tolerance.
    """
    supply = tolerance("ac-supply")
    if supply is None or nameplate_volts() is None:
        return []
    found, dropped = [], resistors(model).dropped
    names = class_names(model)
    lines = voltages(model).lines
    guessed = lines.keys() - voltages(model).three_phase
    for load, unknown_from in zip(voltages(model).checked, untold(model), strict=True):
        if not load.each or not dropped.isdisjoint(points_of(model, load.rec, load.pins)):
            continue
        rec = load.rec
        stated = [v for v in rec.values if describes(v, load.part)]
        mine = list(with_tolerances(stated))
        band = next((v.quantity for v in mine if isinstance(v.quantity, Tolerance)), None)
        # A tolerance that doesn't read leaves the part's band unknown, not exact. The part
        # is checked with the widest band that reads, and the finding names no band.
        unknown = _banded(stated) and not _banded(mine)
        widest = Tolerance(1, 1) if unknown else band
        for value in mine:
            if value.kind != "volts" or not isinstance(value.quantity, Voltage):
                continue
            own, part_class = value.quantity, value.part_class
            if part_class is None:
                written_as, where = f"{value.keyword or 'volts'}=", Where(value.file, value.line)
            else:
                # The caret marks the name of the class in the declaration. A relay that its
                # module ships is made by the module's declaration, which names the module.
                declared = rec.included_with or rec
                written_as, where = declared.type, declared.where
            fits = {x.voltage for x in load.each if holds(own, nearest(own, x), widest)}
            wrong = load.misfits(fits)
            if not wrong:
                continue
            text, code = load.text, load.code
            built = f"{own}"
            if band not in (None, EXACT):
                built += f" {band} ({volts_range(*widened(own, band))})"
            gets = []
            for each in wrong:
                across = f"{each.voltage}"
                if band not in (None, EXACT) and each.voltage.ac:
                    across += f" {Tolerance(*supply)} ({volts_range(*swing(each.voltage))})"
                gets.append(f"{across} from {joined(list(each.sources))}")
            got = ", and ".join(gets)
            says = "" if part_class is None else f"{names[part_class]} says that "
            maybe = [x for x in unknown_from if x.voltage is None or same_kind(own, x.voltage)]
            if not fits and maybe:
                unchecked = joined(sorted({name for x in maybe for name in x.names}))
                label = (
                    f"{says}{text} is built for {built}, but it can get {got}; the build can't "
                    f"check the voltage that it can get from {unchecked}"
                )
                steps: list[Words] = list(dict.fromkeys(x.fix for x in maybe if x.fix))
                to = f"{wrong[0].voltage}" if len(wrong) == 1 else "those voltages"
                steps += [
                    Hint("if contacts switch ", code, f" to {to} on purpose, leave it as it is"),
                    Hint("otherwise change the wiring so that ", code, f" gets only {own}"),
                ]
                at = site(where, label, written_as)
                found.append(
                    finding("volts-mismatch", at, hint=spread(steps, "; "), level="warning")
                )
                continue
            if fits:
                label = f"{says}{text} is built for {built}, but it can also get {got}"
                both = (
                    f"write its range in {written_as}"
                    if part_class is None
                    else "use a part that is built for both"
                )
                hint: Words = Hint(
                    "if contacts switch it to that voltage on purpose, leave it as it is; if ",
                    code,
                    f" must take both, {both}; otherwise change the wiring so that ",
                    code,
                    f" gets only {own}",
                )
                at = site(where, label, written_as)
                found.append(finding("volts-mismatch", at, hint=hint, level="warning"))
                continue
            if all(not x.rails and x.pairs <= guessed for x in wrong):
                outputs = {
                    lines[k].rec.part_text(lines[k].part): lines[k].rec.part_code(lines[k].part)
                    for x in wrong
                    for k in x.pairs
                }
                label = f"{says}{text} is built for {built}, but it may get {got}"
                hint = Hint(
                    "the build takes the three pins of ",
                    spread([outputs[name] for name in sorted(outputs)], last=" and "),
                    " as the lines of a three-phase "
                    "supply, and no load on all three shows that. If they are the ends and the "
                    "tap of a winding, write three Source parts in the type, with a voltage for "
                    "each pair. Otherwise change the wiring so that ",
                    code,
                    f" gets only {own}",
                )
                at = site(where, label, written_as)
                found.append(finding("volts-mismatch", at, hint=hint, level="warning"))
                continue
            # A part with two points gets one of several voltages at a time.
            wired = f"is wired across {got}" if len(wrong) == 1 else f"can get {got}"
            if part_class is None:
                label = f"{text} is built for {built} but {wired}"
                ways = [
                    w for x in wrong for w in fixes(code, written_as, own, nearest(own, x), band)
                ]
            else:
                label = f"{says}{text} is built for {built}, but {text} {wired}"
                ways = [w for x in wrong for w in class_fixes(code, own, band, nearest(own, x))]
            ways += [way for x in wrong for way in range_fixes(own, widest, x, lines)]
            # Two voltages can give the same clause. The clauses that change volts= come first.
            clauses = sorted(
                dict.fromkeys(ways), key=lambda way: not str(way).startswith("change ")
            )
            hint = spread(clauses, ", or ")
            # With two wrong voltages, the advice about one rail doesn't cover the other one.
            rail = rail_hint(wrong[0].short_line, own, wrong[0].voltage, band)
            if rail is not None and len(wrong) == 1:
                hint = Hint(f"{rail}; otherwise ", hint)
            at = site(where, label, written_as)
            found.append(finding("volts-mismatch", at, hint=hint))
    return found


def volts_missing(model: Model) -> list[Finding]:
    """Note each `Rail.supply()` whose loads nothing checks, at its declaration.

    The build measures a voltage only between two rails of one supply. So a
    supply of one line and no neutral gets a `supply-one-line` info, also
    when it states a voltage. A supply with no `volts=` gets a
    `volts-missing` info, and `volts_mismatch` skips the loads on it. So does
    a DC supply of three or more rails, because the build can't tell the
    voltage between two of them (`tells()`).

    The check runs only on a build with no error (`ADVICE`), because an
    error can make it wrong. A `volts=` that the build can't read is an
    error, and it leaves the lines with no voltage. A name that two supplies
    share is an error too. Without an error, a line has no voltage only
    when its supply writes no `volts=`, and the names of the rails tell the
    supplies apart.
    """
    supplies: dict[tuple[str, ...], list[Rail]] = {}
    for rail in model.project.rails:
        if not rail.is_earth and not rail.neutral:
            supplies.setdefault(rail.supply_names, []).append(rail)
    found = []
    for names, lines in supplies.items():
        neutral = len(names) > len(lines)
        named = joined([line.name for line in lines])
        if len(lines) == 1 and not neutral:
            found.append(
                finding(
                    "supply-one-line",
                    lines[0].where,
                    problem=f"{named} is the only rail of its supply, so nothing checks the "
                    "loads on it.",
                    hint=Hint(
                        "declare the return in the same call, such as ",
                        _with_return(model, lines[0]),
                    ),
                    level="info",
                )
            )
            continue
        volts = lines[0].voltage
        if volts is not None:
            if volts.dc and len(names) > 2:
                first, last = lines[0], _rails(model, names)[-1]
                pair = f'{_quoted(first)}, neutral={_quoted(last)}, volts="{written(volts)}"'
                found.append(
                    finding(
                        "volts-missing",
                        lines[0].where,
                        problem=f"{joined(list(names))} are {len(names)} rails of one DC supply, "
                        "and the build can't tell the voltage between two of them, so nothing "
                        "checks the loads on them.",
                        hint=Hint(
                            "if the loads use only two of these rails, declare those two alone "
                            "and write the voltage between them, such as ",
                            Code(first.code, ", ", last.code, f" = Rail.supply({pair})"),
                            "; if they use more, nothing clears this note",
                        ),
                        level="info",
                    )
                )
            continue
        state, them = ("states", "it") if len(lines) == 1 else ("state", "them")
        example = _example(len(lines), neutral)
        found.append(
            finding(
                "volts-missing",
                lines[0].where,
                problem=f"{named} {state} no voltage, so nothing checks the loads on {them}.",
                hint=f'write the voltage of the supply, such as volts="{example}"',
                level="info",
            )
        )
    return found


def _rails(model: Model, names: tuple[str, ...]) -> list[Rail]:
    """Return the rails of the supply that has *names*, the neutral last."""
    rails = [rail for rail in model.project.rails if rail.supply_names == names]
    return sorted(rails, key=lambda rail: names.index(rail.name))


def _with_return(model: Model, line: Rail) -> Code:
    """Return the declaration of the supply of *line* with a return, whose name no rail has."""
    volts = "24vdc" if line.voltage is None else written(line.voltage)
    back = New("N", quoted=True)
    return Code(
        *(line.code, ", ", New("N")),
        *(f" = Rail.supply({_quoted(line)}, neutral=", back, f', volts="{volts}")'),
    )


def _quoted(rail: Rail) -> str:
    """Return the name of *rail* as a declaration writes it."""
    return json.dumps(rail.name, ensure_ascii=False)


def _example(lines: int, neutral: bool) -> str:
    """Return a voltage that a supply of *lines* lines, with a neutral or not, accepts."""
    # With a neutral and two or more lines, the supply needs the long form. The long form
    # gives the voltage to the neutral too. With one line, a short form gives it.
    if not neutral:
        return "480vac"
    if lines == 1:
        return "120vac"
    return "120/240vac" if lines == 2 else "480y/277vac"


def tolerance_unlisted(model: Model) -> list[Finding]:
    """Report each `tolerance_of()` whose kind no tolerances table lists, as `rating-value`.

    The finding points at the line that states the tolerance, once for each
    line and kind. The build leaves the tolerance out (`with_tolerances()`).
    When a tolerances table has a problem, the build can't tell which kinds
    the tables list, so it reports nothing here. The `data-file` error
    reports the problem.
    """
    found = []
    seen: set[tuple[str, int, str]] = set()
    for rec in model.project.devices:
        for value in (*rec.values, *rec.ratings):
            match value.quantity:
                case TableTolerance(kind=kind) if unlisted(kind):
                    if (value.file, value.line, kind) in seen:
                        continue
                    seen.add((value.file, value.line, kind))
                    label = f'no tolerances table lists the kind "{kind}"'
                    hint = (
                        f'add a row for "{kind}" to a tolerances table, or write the tolerance '
                        "as a number, such as tolerance=0.10"
                    )
                    at = site(Where(value.file, value.line), label, f'"{kind}"')
                    found.append(finding("rating-value", at, hint=hint))
                case _:
                    pass
    return found


def lines_not_ac(model: Model) -> list[Finding]:
    """Warn about each output with three pins whose stated voltage is not AC, as `rating-value`.

    The build reads the voltage between two of three pins only as AC
    (`volts.supply_lines()`), so it checks no load against a DC voltage.
    """
    found = []
    for rec in model.project.devices:
        for value in rec.values:
            volts = value.quantity
            if value.kind != "volts" or not isinstance(volts, Voltage) or not volts.dc:
                continue
            if len(value.parts) != 1 or not has_lines(rec.parts.get(value.parts[0])):
                continue
            keyword = f"{value.keyword or 'volts'}="
            label = (
                f"{rec.part_text(value.parts[0])} has three pins, and the build can't tell the "
                f"voltage between two of them from {volts}, so it checks no load against it"
            )
            ac = written(replace(volts, ac=True, dc=False))
            hint = (
                f'if the pins are the three lines of an AC output, write {keyword}"{ac}"; '
                "otherwise write one Source part for each side in the type, such as pos and neg, "
                "with the voltage for the pair"
            )
            at = site(Where(value.file, value.line), label, keyword)
            found.append(finding("rating-value", at, hint=hint, level="warning"))
    return found


def _banded(values: list[Value]) -> bool:
    """Say whether *values* hold a tolerance."""
    return any(value.kind == "tolerance" for value in values)


def describes(value: Value, part: str) -> bool:
    """Say whether *value* is a voltage or a tolerance that the check reads for *part*.

    A value describes each part that it names, such as one `volts=` for
    four coils. A voltage on two parts is a supply's output pair, as
    `supply_pairs()` reads it, and so is a tolerance on two parts. The
    check reads neither of them.
    """
    return value.kind in ("volts", "tolerance") and part in value.parts and len(value.parts) != 2


def class_fixes(code: Code, own: Voltage, band: Tolerance | None, volts: Voltage) -> list[Words]:
    """Return each change that lets part *code*, built for *own* by its part class, hold *volts*.

    The voltage is a fact about the part, so the fix is another wiring or
    another part. A `volts=` on the declaration would contradict the class,
    which is the warning `rating-differs`.
    """
    found = [Hint("wire ", code, f" across {own}")] if holds(own, own, band) else []
    return [*found, f"use a part that is built for {volts}"]


def range_fixes(
    own: Voltage, band: Tolerance | None, across: Across, lines: Mapping[tuple[int, int], Lines]
) -> list[Words]:
    """Return the range to write on a drive whose stated voltage is above *own*, as a hint clause.

    A drive can be set below its highest voltage, and never above it.
    """
    at = replace(across.voltage, low=own.high, high=own.high)
    if len(across.pairs) != 1 or own.high >= across.voltage.low or not holds(own, at, band):
        return []
    (key,) = across.pairs
    if key not in lines:
        return []
    rec = lines[key].rec
    keyword = rec.values[key[1]].keyword or "volts"
    span = written(replace(across.voltage, low=own.high))
    return [f'write {keyword}="{span}" if {py_name(rec.tag)} can be set to {at}']


def rail_hint(
    line: str | None, own: Voltage, volts: Voltage, band: Tolerance | None = None
) -> str | None:
    """Return advice for rail *line* when its short form may hide a lower voltage to neutral.

    *line* is the short-form line that the load runs from to the neutral,
    or None. The advice uses the load's own number. A 347 V lamp on a
    600 V line fits a wye: 347 × √3 is about 600. A 120 V lamp on a 240 V
    line fits split phase: 120 × 2 is 240. Anything else gets no advice.
    A DC rail gets none, because a wye and split phase are AC. There is no
    advice either when the load's *band* can't take the swing
    of its own number, because the advice would not clear the error.
    """
    if line is None or own.low != own.high or not own.ac or not volts.ac:
        return None
    if not holds(own, Voltage(own.low, own.low, ac=True, dc=False), band):
        return None
    load, rail = own.low, volts.low
    supply = f"in the Rail.supply() line that declares {line}"
    if abs(load * math.sqrt(3) - rail) <= 0.01 * rail:
        return f'if {line} is one phase of a wye, write volts="{rail:g}y/{load:g}vac" {supply}'
    if abs(load * 2 - rail) <= 0.01 * rail:
        return f'if {line} is split phase, write volts="{load:g}/{rail:g}vac" {supply}'
    return None


def nearest(own: Voltage, across: Across) -> Voltage:
    """Return the voltage that a part built for *own* gets, when *across* gives it.

    It is the stated voltage. When that is a range that a drive can be set
    to, it is the voltage in the range that is nearest to *own*.
    """
    volts = across.voltage
    if not across.settable:
        return volts
    # The two ranges meet, or one end of the drive's range is the nearest voltage.
    at = min(max(own.low, volts.low), volts.high)
    return replace(volts, low=at, high=at)


def same_kind(own: Voltage, volts: Voltage) -> bool:
    """Say whether a part built for *own* takes AC if *volts* is AC, and DC if it is DC."""
    return (own.ac or not volts.ac) and (own.dc or not volts.dc)


def holds(own: Voltage, volts: Voltage, band: Tolerance | None = None) -> bool:
    """Say whether a part built for *own*, with tolerance *band*, may be wired across *volts*.

    With no band, the part's own range must hold the nominal voltage
    across it, or the part is rated for a system of that voltage
    (`rated_for()`). With `EXACT`, only its own range counts. With any other
    band, the part's range, widened by the band, must hold the lowest and
    highest voltage that the supply gives (`swing()`).
    """
    kind = same_kind(own, volts)
    if band is None or band == EXACT:
        inside = own.low <= volts.low and volts.high <= own.high
        return kind and (inside or (band is None and rated_for(own, volts)))
    (low, high), (least, most) = widened(own, band), swing(volts)
    return kind and low <= least and most <= high


def rated_for(own: Voltage, system: Voltage) -> bool:
    """Say whether *own* is the one voltage that makers rate a load for on an AC *system*.

    The data files list the pairs, such as 230 V on a 240 V system.
    """
    if not (own.ac and system.ac) or own.low != own.high or system.low != system.high:
        return False
    return (system.low, own.low) in (nameplate_volts() or ())


def fixes(
    code: Code, keyword: str, own: Voltage, volts: Voltage, band: Tolerance | None
) -> list[Words]:
    """Return each change to the drawing that lets part *code* hold *volts*, as hint clauses.

    *own* is what `keyword` states, and *band* is the part's tolerance.
    Every clause clears the error if you follow it, and no clause names
    the voltage that the drawing already gives. The list is never empty.
    A changed voltage that the band can't hold also names the tolerance
    that it needs.
    """
    found: list[Words] = []
    if volts != own:
        change = f'change {keyword} to "{written(volts)}"'
        if band is not None and not holds(volts, volts, band):
            change += f" and write tolerance={python(wider(volts, volts, band))}"
        found.append(change)
        if holds(own, own, band):
            found.append(Hint("wire ", code, f" across {own}"))
    if band is not None and band != EXACT:
        need = wider(own, volts, band)
        # tolerance() refuses an end over 1, so the hint offers no wider tolerance.
        if max(need.minus, need.plus) <= 1 and holds(own, volts, need):
            found.append(
                Hint(f"write tolerance={python(need)} if ", code, "'s datasheet allows it")
            )
        if holds(own, volts, EXACT):
            found.append("write tolerance=0 to compare the stated voltages only")
    return found


def wider(own: Voltage, volts: Voltage, band: Tolerance) -> Tolerance:
    """Return *band*, with each end widened as far as a part built for *own* needs to hold *volts*.

    A widened end is rounded up to a whole percent.
    """
    least, most = swing(volts)
    needs = (1 - least / own.low, most / own.high - 1)
    ends = (
        have if have >= need else math.ceil(round(need * 100, 6)) / 100
        for have, need in zip((band.minus, band.plus), needs, strict=True)
    )
    return Tolerance(*ends)


def python(band: Tolerance) -> str:
    """Return *band* as a drawing writes `tolerance=`: "0.05" or "(0.15, 0.1)"."""
    if band.minus == band.plus:
        return f"{band.minus:g}"
    return f"({band.minus:g}, {band.plus:g})"


def widened(own: Voltage, band: Tolerance) -> tuple[float, float]:
    """Return the lowest and highest voltage that a part built for *own* takes within *band*."""
    return own.low * (1 - band.minus), own.high * (1 + band.plus)


def swing(volts: Voltage) -> tuple[float, float]:
    """Return the lowest and highest voltage that a supply of *volts* gives.

    An AC voltage comes from an incoming line or a transformer that the line
    feeds, so it swings by the "ac-supply" tolerance. A DC supply regulates
    its output, so a DC voltage stays at its nominal value. When the build
    can't read the "ac-supply" tolerance, an AC voltage stays at its nominal
    value too. The `data-file` error reports the problem.
    """
    minus, plus = (tolerance("ac-supply") if volts.ac else None) or (0.0, 0.0)
    return volts.low * (1 - minus), volts.high * (1 + plus)


def volts_range(low: float, high: float) -> str:
    """Return *low* to *high* as a message writes it, such as "414..506 V"."""
    return f"{round(low, 1):g}..{round(high, 1):g} V"


def written(volts: Voltage) -> str:
    """Return *volts* as a drawing writes it, such as "24vdc"."""
    unit = "vac/dc" if volts.ac and volts.dc else "vac" if volts.ac else "vdc"
    span = f"{volts.low:g}" if volts.low == volts.high else f"{volts.low:g}..{volts.high:g}"
    return span + unit
