"""Checks on strips, cables and named screws: tags, and what each one connects to."""

from __future__ import annotations

from collections.abc import Sequence
from math import isfinite

from ferrule.bars import bars
from ferrule.bonds import groundable
from ferrule.checks._common import connection_at, joined, sources_at
from ferrule.checks.grounding import ONE_LINE, lines_to_ground, shorts_on_earth
from ferrule.checks.series import meeting, not_fed
from ferrule.connect import side_code
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.grammar import ground_hint
from ferrule.groups import groups
from ferrule.hints import Code, Hint, Words
from ferrule.model import Model
from ferrule.parts import Through
from ferrule.project import DeviceRec, Element, name_order, part_name
from ferrule.screws import UnfedScrew
from ferrule.strips import TerminalPart
from ferrule.terminals import Full


def strip_tag(model: Model) -> list[Finding]:
    """Report each strip with terminals whose tag a device, or such a strip elsewhere, also has.

    A cable whose cores are named counts as such a strip. The wire list would
    show two ends with one name. Two strips in one location, and two cables,
    have a `duplicate-tag` finding from the recorder. A device that takes
    its tag from the strip, such as a ZIPLink cable, shares it on purpose.
    """
    found = []
    strips = [strip._rec for strip in model.project.strips if strip._rec.parts]
    cables = [cable._rec for cable in model.project.cables]
    named = [rec for rec in cables if id(rec) in model.collected.used]
    recs = [*strips, *named]
    for i, rec in enumerate(recs):
        others = [s for s in recs[:i] if s.location is not rec.location]
        for other in [*model.project.devices, *others]:
            if other.tag == rec.tag and other.lender is not rec:
                token = f'"{rec.tag}"'
                kind, spots = ("cable", "cores") if rec in named else ("strip", "terminals")
                found.append(
                    finding(
                        "duplicate-tag",
                        site(rec.where, token=token),
                        site(other.where, token=token),
                        problem=f"The tag {rec.tag} is declared twice.",
                        hint=f"give the {kind} a tag of its own, because wires name its {spots}",
                    )
                )
                break
    return found


def terminal_not_fed(model: Model) -> list[Finding]:
    """Report each terminal or bank that something starts from and that no circuit reaches.

    Terminals that a comb or a row joins are one place, and a place has one
    finding. It points at a terminal that no row lands on, when there is one.
    A place also counts as fed when a `power()`, `ret=` or `.pin()` names a
    terminal of the place that `.spare()` marks. A wire that the drawing
    does not show feeds that terminal. Where loads meet, as in the middle of a
    star, `series.meeting()` says whether the place needs a row.
    """
    col = model.collected
    links = [c for c in col.connections if c.a in col.terminals and c.b in col.terminals]
    place = groups([(c.a, c.b) for c in links])
    tied = groups([(c.a, c.b) for c in links if c.kind == "bar"])
    fed = {place(c.b) for c in col.connections if c.line and c.b in col.terminals}
    fed |= {place(n) for n in col.unresolved & col.terminals}
    marked = _marked(model)
    fed |= {place(node) for el, node in col.taps if _names(el) in marked}
    landed = {tied(node) for _, node, _ in col.lands}
    found: dict[int, Finding] = {}
    taps = sorted(col.taps, key=lambda tap: (tied(tap[1]) in landed, _spot(tap[0].where)))
    for el, node in taps:
        if place(node) in found or place(node) in fed:
            continue
        each = not_fed(
            model,
            node,
            site(el.where, f"no row feeds {el.text}"),
            _row_of_ground(model, el, node)
            or Hint(
                "end a row on it with ",
                Code("feed(", el.code, ")"),
                ", or pass a row through it: ",
                Code("with wire(", el.code, "): ..."),
            ),
        )
        if each is None:
            fed.add(place(node))
        else:
            found[place(node)] = each
    return list(found.values())


def _row_of_ground(model: Model, el: Element, node: int) -> Hint | None:
    """Return the row that grounds a supply through *el*, the terminal *node*, or None.

    The drawing has a `.pin()` from an output that a panel may ground to the
    terminal, and a row from the terminal to the earth rail. The hint makes
    one row of the two. It is None when another `.pin()` names the terminal
    too, because that pin would stay on the line of the supply.
    """
    col = model.collected
    ends = [c.ground for c in col.connections if c.ground is not None and c.a == node]
    pins = [c for c in col.connections if c.kind == "pin" and c.a == node]
    sources = sources_at(model, node)
    if not ends or len(pins) != 1 or len(sources) != 1:
        return None
    pinned = col.nodes[pins[0].b]
    if not groundable(col.nodes[min(sources)]) or pinned.device is None or pinned.pin is None:
        return None
    if shorts_on_earth(model, [pinned.index]):
        return Hint(ONE_LINE)
    line = pinned.device.screw_code(pinned.pin)
    row = Code("with power(", line, "), wire(", el.code, "): feed(", ends[0].rail.code, ")")
    return Hint(f"to ground {pinned.text}, write one row: ", row, ". Remove its .pin()")


def open_mates(model: Model) -> dict[int, int]:
    """Return the other pin of the pole of each unfed screw, for the poles with no wire on either side.

    The `not-fed` finding of the screw names both pins. The common of a
    changeover contact is in two poles, and has no such pin. Where loads meet
    at the screw (`series.meeting()`), the other pin has a finding of its own.
    """
    col = model.collected
    found: dict[int, int] = {}
    for screw in model.unfed:
        rec = screw.element.device
        poles = [
            {col.pin(rec, a.name), col.pin(rec, b.name)}
            for part in rec.parts.values()
            if isinstance(part, Through)
            for a, b in (*part.poles, *part.nc)
        ]
        mates = [pole - {screw.node} for pole in poles if screw.node in pole]
        if screw.ring or len(mates) != 1 or meeting(model, screw.node)[0] != "error":
            continue
        for mate in mates[0]:
            known = mate in model.connected or mate in model.unresolved or mate in model.spared
            if not known and model.id(mate) not in model.spares:
                found[screw.node] = mate
    return found


def screw_not_fed(model: Model) -> list[Finding]:
    """Report each device screw that something starts from and that nothing else connects.

    Screws that are wired only to each other in a ring have one finding. A
    device with its supply on the load side has one finding for all of its
    poles. Where loads meet at a screw, `series.meeting()` says whether the
    screw needs a wire.
    """
    found = []
    backward: dict[int, list[UnfedScrew]] = {}
    for screw in model.unfed:
        each = _not_fed(model, screw)
        if each is None:
            continue
        if screw.backward is None or screw.ring or each.level == "warning":
            found.append(each)
        else:
            backward.setdefault(id(screw.element.device), []).append(screw)
    return found + [_backward(screws) for screws in backward.values()]


def _backward(screws: Sequence[UnfedScrew]) -> Finding:
    """Return the finding for a device whose supply is on the load side of the poles of *screws*.

    When the supply comes through another switch the right way, that switch
    can be meant to feed the same load, such as the second contactor of a
    pair. The mistake is then a missing feed or a turned device, and the hint
    gives both ways out. When only a neutral is there, nothing feeds the
    device, and the finding names the neutral.
    """
    rec = screws[0].element.device
    order = list(rec.pins)
    pairs = [screw.backward for screw in screws if screw.backward is not None]
    pairs.sort(key=lambda pole: order.index(pole[0].name))
    line, load = (
        joined([rec.screw_number(pin) for pin in side]) for side in zip(*pairs, strict=True)
    )
    pin, the_wire = ("pin", "the wire") if len(pairs) == 1 else ("pins", "the wires")
    at = sorted(dict.fromkeys(screw.element.where for screw in screws), key=_spot)
    label = f"the supply of {rec.called} is on {pin} {load}, its load side"
    hint = f"move the supply to {pin} {line}, and start {the_wire} to the load at {pin} {load}"
    neutrals = sorted({screw.neutral for screw in screws}, key=name_order)
    if all(neutrals):
        label = f"only the neutral {joined(neutrals)} comes to {pin} {load} of {rec.called}, "
        label += f"its load side, and nothing comes to {pin} {line}"
        hint = f"feed {pin} {line} from a line, and put {the_wire} to the load on {pin} {load}"
    elif any(screw.through_switch for screw in screws):
        label = f"a supply comes to {pin} {load} of {rec.called}, its load side, "
        label += f"and none to {pin} {line}"
        hint = f"feed {pin} {line}. Or, if {rec.called} is the wrong way round, {hint}"
    return finding("not-fed", site(at[0], label), *at[1:], hint=hint)


def _not_fed(model: Model, screw: UnfedScrew) -> Finding | None:
    """Return the finding for *screw*, which nothing connects, or None when loads feed it."""
    text = screw.element.text
    hint: Words = "connect this screw to its point with a row, a .pin() or ret="
    part = _part_to_feed(model, screw)
    if part is not None:
        hint = Hint("end a row on the part with ", Code("feed(", part, ")"))
    hint = ground_hint(model.project, screw.element.device, screw.element.screw or "") or hint
    label = f"nothing else connects {text}"
    mate = open_mates(model).get(screw.node)
    if mate is not None:
        label += f", and {model.text(mate)} on the other side of its pole is unconnected too"
        hint = "connect both screws to their points with a row, a .pin() or ret="
    if screw.ring:
        label = f"the wires from {text} lead back to it, and nothing else connects it"
    return not_fed(model, screw.node, site(screw.element.where, label), hint)


def _part_to_feed(model: Model, screw: UnfedScrew) -> Code | None:
    """Return the part that has *screw* on one side and a connected pin on the other.

    A `.pin()` on the line side of K1 does not connect its load side.
    `feed(K1)` does.
    """
    col, device = model.collected, screw.element.device
    for name, part in device.parts.items():
        if not isinstance(part, Through):
            continue
        for nc, poles in ((False, part.poles), (True, part.nc)):
            for line, load in poles:
                ends = [col.pin(device, line.name), col.pin(device, load.name)]
                if part.symmetric and ends[0] == screw.node:
                    ends.reverse()
                if ends[1] == screw.node and ends[0] in model.connected:
                    return side_code(device, name, nc)
    return None


def terminal_not_started(model: Model) -> list[Finding]:
    """Warn about each terminal or bank that a `feed()` ends on and that nothing starts from.

    A `wire()` header that names the terminal starts from it too. A comb
    makes two banks one. A `feed()` that ends on a terminal that `.spare()`
    marks counts as a start too. A wire that the drawing does not show
    leaves that terminal. A terminal where the row of a line to ground meets
    a ground row has a `rows-joined` finding, which moves that row away.
    """
    col = model.collected
    tied = groups([(c.a, c.b) for c in col.connections if c.kind == "bar"])
    started = {tied(node) for _, node in col.taps}
    for meet in model.meets:
        if lines_to_ground(model, meet.rows) is not None:
            started |= {tied(c.b) for c in meet.rows}
    # A statement that a finding left out may start from the terminal.
    started |= {tied(node) for node in col.unresolved & col.terminals}
    started |= {tied(node) for _, node, verb in col.lands if verb == "wire"}
    # The next row of a `chain()` starts there.
    started |= {tied(c.a) for c, _ in model.wire_of if c.chain is not None}
    marked = _marked(model)
    started |= {tied(node) for el, node, _ in col.lands if _names(el) in marked}
    found: dict[int, Finding] = {}
    for el, node, _ in sorted(col.lands, key=lambda land: _spot(land[0].where)):
        if tied(node) in started or tied(node) in found:
            continue
        found[tied(node)] = finding(
            "not-started",
            site(el.where, f"nothing starts from {el.text}"),
            hint=Hint(
                "start a row from it with ",
                Code("power(", el.code, ")"),
                ", or remove the feed()",
            ),
            level="warning",
        )
    return list(found.values())


def spare_wired(model: Model) -> list[Finding]:
    """Report each terminal that `.spare()` marks and that the rows wire on both sides.

    The check reads what the rows say, not which way the wires run, so the
    order of the rows cannot change it. The check counts a `wire()` header
    that names the terminal as wiring both of its sides. It counts a `feed()`
    that ends on it, with a `power()`, `ret=` or `.pin()` that starts from it,
    the same way.

    A plug on the terminal, such as a sensor's in a field box, carries a
    lead to it. So a row or a `.pin()` that wires a pin of the plug wires
    the terminal too (`_plugged_rows`).
    """
    col = model.collected
    found = []
    for strip in model.project.strips:
        for part, spare in strip._spares.items():
            key = (id(strip._rec), part)
            lands = [(el, verb) for el, _, verb in col.lands if _names(el) == key]
            taps = [el for el, _ in col.taps if _names(el) == key]
            both = any(verb == "wire" for _, verb in lands) or bool(lands and taps)
            heads, plugged = _plugged_rows(model, strip._rec, part)
            if both:
                problem = (
                    f"The rows wire {spare.text} on both sides, so its .spare() mark is wrong."
                )
                fix = "remove the wire on one side"
            elif plugged:
                # The call may write a bare marking, such as "1.4", which a row writes as BOX1["1.4"].
                tag = strip._rec.tag
                text = spare.token if spare.token.startswith(tag) else f"{tag}[{spare.token}]"
                who = " and ".join(heads)
                verbs = "plugs into" if len(heads) == 1 else "plug into"
                carry = "carries" if len(heads) == 1 else "carry"
                problem = f"{who} {verbs} {text} and {carry} a wire, so its .spare() mark is wrong."
                fix = f"plug {who} into another port"
            else:
                continue
            named = [el.where for el in [*(el for el, _ in lands), *taps]]
            rows = sorted({*named, *plugged}, key=_spot)
            found.append(
                finding(
                    "spare-connected",
                    site(spare.where, token=spare.token),
                    *rows,
                    problem=problem,
                    hint=f"remove {spare.token} from .spare(), or {fix}",
                )
            )
    return found


def _plugged_rows(model: Model, rec: DeviceRec, part: str) -> tuple[list[str], list[Where]]:
    """Return the devices whose plug on the terminal *part* of *rec* carries a wire, and its rows.

    The plug may sit on another plug, as a sensor's does on an extension
    in a port, so the walk climbs the whole stack of mounts. The rows are
    where a row or a `.pin()` wires a plug pin of the stack.
    """
    col = model.collected
    node = col.pins.get((id(rec), part))
    if node is None:
        return [], []
    plugs: set[int] = set()
    above = {node}
    while above:
        above = {c.b for c in col.connections if c.kind == "mount" and c.a in above} - plugs
        plugs |= above
    wired = [
        c
        for c in col.connections
        if c.kind not in ("mount", "join", "bar", "jumper") and {c.a, c.b} & plugs
    ]
    heads = {
        id(device): device.called
        for c in wired
        for n in {c.a, c.b} & plugs
        if (device := col.nodes[n].device) is not None
    }
    return list(heads.values()), [c.where for c in wired]


def _names(el: Element) -> tuple[int, str | None]:
    """Return the strip and the terminal that the row element *el* names."""
    return (id(el.device), el.part)


def _marked(model: Model) -> set[tuple[int, str | None]]:
    """Return the terminals that `.spare()` marks, as `_names` returns them."""
    return {(id(strip._rec), part) for strip in model.project.strips for part in strip._spares}


# One wire per clamp is shop practice, so each hint of `terminal-full` says so.
_ONE_PER_CLAMP = (
    "one wire per clamp is shop practice: join two wires in a twin ferrule, or jumper to "
    "the next terminal"
)


def terminal_full(model: Model) -> list[Finding]:
    """Warn about each separate terminal, and each terminal of a bank that rows name, that has too many wires.

    A terminal accepts the number of wires that its group's `wires=` states,
    or its part's rating, or two. Going over is a
    warning, because a twin ferrule or a jumper may still make it right.

    A terminal with a wire to a place that another finding left in doubt
    gets no warning (`_unsure`). Once the user fixes that finding, a cable
    there may join some of the wires into one, so the count is not yet
    known.
    """
    col = model.collected
    unsure = _unsure(model)
    found = []
    for node, limit in col.limits.items():
        wires = [w.connection for w in model.wires if node in (w.connection.a, w.connection.b)]
        if any(col.bar(n) in unsure for c in wires for n in (c.a, c.b) if n != node):
            continue
        if len(wires) > limit:
            rated = _rated(model, node)
            if rated is not None:
                fix = f"use a part whose terminals accept {len(wires)}"
            else:
                fix = (
                    f"write wires={len(wires)} in its Terminals(...) if the part accepts that many"
                )
            found.append(
                finding(
                    "terminal-full",
                    # Two wires of one row, or of one ret=, show one frame.
                    *dict.fromkeys(sorted((connection_at(c) for c in wires), key=_spot)),
                    problem=f"{model.text(node)} has {len(wires)} wires, and the terminal "
                    f"accepts {limit}.",
                    hint=f"{_ONE_PER_CLAMP}. Or land a wire on another terminal, use a Bank "
                    f"for this point, or {fix}",
                    level="warning",
                )
            )
    return found + [_bank_full(full) for full in model.picks.full]


def _unsure(model: Model) -> set[int]:
    """Return the places whose wires another finding leaves in doubt.

    The pins of a device with a face that a finding left out are such
    places, and so are the pins of a device that a mistake left unmounted.
    A device with a plug face is such a device too when a finding reports its
    `.mount()` call (`DeviceRec.mount_lost`), because its cable is missing.
    So is each place where the flying leads of two cables plug in (`Model.crowded`).
    """
    col = model.collected
    unsure = {place for place, _ in model.crowded}
    for rec in model.project.devices:
        unplugged = rec.mount_lost and any(face.plug for face in rec.attach.values())
        if rec.lost or unplugged or id(rec) in col.unmounted:
            unsure |= {col.bar(col.pin(rec, name)) for name in rec.pins}
    return unsure


def _rated(model: Model, node: int) -> TerminalPart | None:
    """Return what the part class of the separate terminal *node* states, or None."""
    col = model.collected
    for strip in model.project.strips:
        for key, rated in strip._terminal_parts.items():
            if col.pins.get((id(strip._rec), key)) == node:
                return rated
    return None


def _bank_full(full: Full) -> Finding:
    """Return the finding for a terminal of a bank that rows name, when it has too many wires."""
    tag = full.strip.tag
    mark = full.terminal.marking
    wires = len(full.wires)
    room = f"room for {count(full.room, 'wire')}" if full.room else "no room"
    if len(full.combs) == 1:
        problem = f"{full.terminal} has {count(wires, 'wire')}, and it has {room}."
    else:
        problem = (
            f"{tag} has {len(full.combs)} terminals marked {mark}. "
            f"They have {count(wires, 'wire')}, and {room}."
        )
    if sum(full.combs) == 1:
        problem += " A comb takes the place of a wire."
    elif full.combs and sum(full.combs) > 1:
        problem += " Each comb takes the place of a wire."
    need = 1
    while sum(max(need - combs, 0) for combs in full.combs) < wires:
        need += 1
    bank = full.strip.part_code(full.bank.name)
    larger = f"write wires={need} in its Bank(...) if the part accepts that many"
    if full.bank.part is not None:
        larger = f"use a part whose terminals accept {need}"
    if any(str(other) != mark for other in full.bank.marks):
        other = f"name another terminal of {part_name(tag, full.bank.name)}, write "
        ways = Hint(other, bank, f" so that the build picks one, or {larger}")
    else:
        ways = Hint(f"add terminals to {part_name(tag, full.bank.name)}, or {larger}")
    frames = sorted({connection_at(w.connection) for w in full.wires}, key=_spot)
    hint = Hint(f"{_ONE_PER_CLAMP}. Or ", ways)
    return finding("terminal-full", *frames, problem=problem, hint=hint, level="warning")


def bar_cut(model: Model) -> list[Finding]:
    """Warn about each bank whose size no jumper bar of its part fits, so a bar must be cut.

    The BOM lists the next larger bar, and the bank keeps the size that the
    drawing writes. A bank longer than the longest bar
    takes longest bars first, and only its last bar may need cutting.
    """
    found = []
    for strip in model.project.strips:
        for bank in strip._banks:
            if bank.part is None:
                continue
            for bar in bars(len(bank.marks), bank.part.jumpers):
                if not bar.cut:
                    continue
                sizes = ", ".join(str(poles) for poles, _ in bank.part.jumpers)
                found.append(
                    finding(
                        "bar-cut",
                        bank.at or strip.where,
                        problem=f"{strip.tag}:{bank.name} has {len(bank.marks)} terminals. The "
                        f"BOM lists a {bar.poles}-pole {bar.part}, cut to join {bar.joins}.",
                        hint=f"cut the bar, or give the bank a size that the bars of "
                        f"{bank.part.part} fit: {sizes} poles",
                        level="warning",
                    )
                )
    return found


def strip_too_small(model: Model) -> list[Finding]:
    """Warn about each bank with too little room for its wires or for the combs beside it.

    Banks that a comb or a wire joins share their room. When a wire that could
    land on any of them finds none, they get one finding. It counts the ends of
    wires, because a wire between two of the banks can find no room at both. The
    order of the rows decides which rows it shows, but not how many ends.
    """
    found = []
    for rec, bank in model.picks.no_comb:
        found.append(
            finding(
                "strip-too-small",
                rec.where,
                problem=f"{rec.tag}:{bank.name} has no room for the combs beside it.",
                hint=f"{_larger([bank.wires])}, and each comb takes the place of a wire",
                level="warning",
            )
        )
    accepts = {
        model.collected.pin(strip._rec, bank.name): bank.wires
        for strip in model.project.strips
        for bank in strip._banks
    }
    for banks, wires in model.picks.no_room.items():
        has, what = ("has", "wire") if len(banks) == 1 else ("have", "wire end")
        found.append(
            finding(
                "strip-too-small",
                *dict.fromkeys(connection_at(w.connection) for w in wires),
                problem=f"{joined([*map(model.text, banks)])} {has} no room for "
                f"{count(len(wires), what)}.",
                hint=_larger([accepts[bank] for bank in banks]),
                level="warning",
            )
        )
    return found


def _larger(wires: list[float]) -> str:
    """Return the hint for joined banks that are too small, with what a terminal of each accepts."""
    bank, its = ("the bank", "its") if len(wires) == 1 else ("one of the banks", "their")
    larger = f"make {bank} larger, or write a larger wires= if the part accepts more"
    # A mistake in `wires=` leaves the number infinite.
    each = " or ".join(str(int(n)) for n in sorted({*wires}) if isfinite(n))
    if not each:
        return larger
    return f"{larger}; each of {its} terminals accepts {each} {'wire' if each == '1' else 'wires'}"


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
