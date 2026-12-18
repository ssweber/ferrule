"""Checks on strips, cables and named screws: tags, and what each one connects to."""

from __future__ import annotations

from ferrule.bars import bars
from ferrule.checks._common import connection_at
from ferrule.connect import Collected, Connection, groups, side_name
from ferrule.declare import Spare, TerminalPart
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.ids import TerminalId
from ferrule.parts import Through
from ferrule.project import Element, part_name
from ferrule.resolve import Model
from ferrule.screws import UnfedScrew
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


def _links(col: Collected) -> list[Connection]:
    """Return the connections of *col* that join two terminals, banks or cores."""
    return [c for c in col.connections if c.a in col.terminals and c.b in col.terminals]


def unfed_terminals(model: Model) -> set[int]:
    """Return each terminal or bank that something starts from and that no circuit reaches.

    `terminal_not_fed` reports them, and says when a terminal counts as fed.
    """
    col = model.collected
    place = groups([(c.a, c.b) for c in _links(col)])
    fed = {place(c.b) for c in col.connections if c.line and c.b in col.terminals}
    fed |= {place(n) for n in col.unresolved & col.terminals}
    marked = _marked(model)
    fed |= {place(node) for el, node in col.taps if _is_marked(marked, el)}
    return {node for _, node in col.taps if place(node) not in fed}


def terminal_not_fed(model: Model) -> list[Finding]:
    """Report each terminal or bank that something starts from and that no circuit reaches.

    Terminals that a comb or a row joins are one place, and a place has one
    finding. It points at a terminal that no row lands on, when there is one.
    A place also counts as fed when a `power()`, `ret=` or `.pin()` names a
    terminal of the place that `.spare()` marks. A wire that the drawing
    does not show feeds that terminal.
    """
    col = model.collected
    links = _links(col)
    place = groups([(c.a, c.b) for c in links])
    comb = groups([(c.a, c.b) for c in links if c.kind == "comb"])
    unfed = unfed_terminals(model)
    landed = {comb(node) for _, node, _ in col.lands}
    found: dict[int, Finding] = {}
    taps = sorted(col.taps, key=lambda tap: (comb(tap[1]) in landed, _spot(tap[0].where)))
    for el, node in taps:
        if place(node) in found or node not in unfed:
            continue
        found[place(node)] = finding(
            "not-fed",
            site(el.where, f"no row feeds {el.text}"),
            hint=f"end a row on it with feed({el.text}), or pass a row through it: "
            f"with wire({el.text}): ...",
        )
    return list(found.values())


def screw_not_fed(model: Model) -> list[Finding]:
    """Report each device screw that something starts from and that nothing else connects.

    Screws that are wired only to each other in a ring have one finding.
    """
    found = []
    for screw in model.unfed:
        text = screw.element.text
        hint = "connect this screw to its point with a row, a .pin() or ret="
        if part := _part_to_feed(model, screw):
            hint = f"end a row on the part with feed({part})"
        label = f"nothing else connects {text}"
        if screw.ring:
            label = f"the wires from {text} lead back to it, and nothing else connects it"
        found.append(
            finding(
                "not-fed",
                site(screw.element.where, label),
                hint=hint,
            )
        )
    return found


def _part_to_feed(model: Model, screw: UnfedScrew) -> str | None:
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
                    return side_name(device, name, nc)
    return None


def terminal_not_started(model: Model) -> list[Finding]:
    """Warn about each terminal or bank that a `feed()` ends on and that nothing starts from.

    A `wire()` header that names the terminal starts from it too. A comb
    makes two banks one. A `feed()` that ends on a terminal that `.spare()`
    marks counts as a start too. A wire that the drawing does not show
    leaves that terminal.
    """
    col = model.collected
    comb = groups([(c.a, c.b) for c in col.connections if c.kind == "comb"])
    started = {comb(node) for _, node in col.taps}
    # A statement that a finding left out may start from the terminal.
    started |= {comb(node) for node in col.unresolved & col.terminals}
    started |= {comb(node) for _, node, verb in col.lands if verb == "wire"}
    marked = _marked(model)
    started |= {comb(node) for el, node, _ in col.lands if _is_marked(marked, el)}
    found: dict[int, Finding] = {}
    for el, node, _ in sorted(col.lands, key=lambda land: _spot(land[0].where)):
        if comb(node) in started or comb(node) in found:
            continue
        found[comb(node)] = finding(
            "not-started",
            site(el.where, f"nothing starts from {el.text}"),
            hint=f"start a row from it with power({el.text}), or remove the feed()",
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
    """
    col = model.collected
    found = []
    for strip in model.project.strips:
        for (part, terminal), spare in strip._spares.items():
            key = (id(strip._rec), part, terminal)
            lands = [(el, verb) for el, _, verb in col.lands if _names(el) == key]
            taps = [el for el, _ in col.taps if _names(el) == key]
            passes = any(verb == "wire" for _, verb in lands)
            if not passes and not (lands and taps):
                continue
            rows = sorted({el.where for el in [*(el for el, _ in lands), *taps]}, key=_spot)
            found.append(
                finding(
                    "spare-connected",
                    site(spare.where, token=spare.token),
                    *rows,
                    problem=f"The rows wire {spare.text} on both sides, so its .spare() mark is wrong.",
                    hint=f"remove {spare.token} from .spare(), or remove the wire on one side",
                )
            )
    return found


def _names(el: Element) -> tuple[int, str | None, TerminalId | None]:
    """Return the strip and the terminal that the row element *el* names."""
    return (id(el.device), el.part, el.terminal)


def _marked(model: Model) -> dict[int, dict[tuple[str, TerminalId | None], Spare]]:
    """Return the terminals that `.spare()` marks, for each strip by the id of its record."""
    return {id(strip._rec): strip._spares for strip in model.project.strips}


def _is_marked(marked: dict[int, dict[tuple[str, TerminalId | None], Spare]], el: Element) -> bool:
    """Say whether the row element *el* names a terminal that `.spare()` marks."""
    return el.part is not None and (el.part, el.terminal) in marked.get(id(el.device), {})


# One wire per clamp is shop practice (#37), so each hint of `terminal-full` says so (#168).
_ONE_PER_CLAMP = (
    "one wire per clamp is shop practice: join two wires in a twin ferrule, or jumper to "
    "the next terminal"
)


def terminal_full(model: Model) -> list[Finding]:
    """Warn about each separate terminal, and each terminal of a bank that rows name, that has too many wires.

    A terminal accepts the number of wires that its item's `wires=` states,
    or its part's rating, or two (decisions #168, #232). Going over is a
    warning, because a twin ferrule or a jumper may still make it right.
    """
    col = model.collected
    found = []
    strips = model.project.strips
    for node, limit in col.limits.items():
        wires = [w.connection for w in model.wires if node in (w.connection.a, w.connection.b)]
        if len(wires) > limit:
            bare = col.bare.get(node)
            who = f"a bare {bare.text}" if bare else "the terminal"
            rated = _rated(model, node)
            if bare and any(
                n >= len(wires) for s in strips if s._rec is bare.device for n in s._wires.values()
            ):
                fix = "name a terminal that accepts more"
            elif rated is not None:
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
                    problem=f"{model.text(node)} has {len(wires)} wires, and {who} "
                    f"accepts {limit}.",
                    hint=f"{_ONE_PER_CLAMP}. Or land a wire on another terminal, use a Bank "
                    f"for this point, or {fix}",
                    level="warning",
                )
            )
    return found + [_bank_full(full) for full in model.picks.full]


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
    bank = part_name(tag, full.bank.name)
    larger = f"write wires={need} in its Bank(...) if the part accepts that many"
    if full.bank.part is not None:
        larger = f"use a part whose terminals accept {need}"
    if any(str(other) != mark for other in full.bank.marks):
        hint = f"name another terminal of {bank}, write {bank} so that the build picks one, or {larger}"
    else:
        hint = f"add terminals to {bank}, or {larger}"
    frames = sorted({connection_at(w.connection) for w in full.wires}, key=_spot)
    hint = f"{_ONE_PER_CLAMP}. Or {hint}"
    return finding("terminal-full", *frames, problem=problem, hint=hint, level="warning")


def bar_cut(model: Model) -> list[Finding]:
    """Warn about each bank whose size no jumper bar of its part fits, so a bar must be cut.

    The BOM lists the next larger bar, and the bank keeps the size that the
    drawing writes (decisions #87, #232). A bank longer than the longest bar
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
                        site(strip.where, token=f'"{bank.name}"'),
                        problem=f"{strip.tag}:{bank.name} has {len(bank.marks)} terminals. The "
                        f"BOM lists a {bar.poles}-pole {bar.part}, cut to join {bar.joins}.",
                        hint=f"cut the bar, or give the bank a size that the bars of "
                        f"{bank.part.part} fit: {sizes} poles",
                        level="warning",
                    )
                )
    return found


def strip_too_small(model: Model) -> list[Finding]:
    """Warn about each strip with too few separate terminals, and each bank with too little room."""
    found = []
    for rec, short, tied, near in model.picks.no_free:
        problem = f"{rec.tag} has no free terminal for {count(len(short), 'row')}."
        hint = "add terminals to the strip's list with Terminals(...)"
        if tied:
            # Mounting ties a terminal to a pin, so a pick would join that pin to the row (#227).
            problem = (
                f"{rec.tag} has no free terminal for {count(len(short), 'row')}, because "
                "mounting ties its terminals to pins."
            )
            hint = (
                f"name the terminal that the row lands on, {near}"
                if near is not None
                else f"each terminal of {rec.tag} carries a pin that mounting ties to it, such as "
                "a card's pin, so land the row on a terminal strip of its own, or name the "
                "terminal of the pin that the row means"
            )
        found.append(
            finding(
                "strip-too-small",
                *(el.where for el in short),
                problem=problem,
                hint=hint,
                level="warning",
            )
        )
    for rec, bank in model.picks.no_comb:
        found.append(
            finding(
                "strip-too-small",
                rec.where,
                problem=f"{rec.tag}:{bank.name} has no room for the combs beside it.",
                hint=f"{_larger(bank.wires)}, and each comb takes the place of a wire",
                level="warning",
            )
        )
    accepts = {
        model.collected.pin(strip._rec, bank.name): bank.wires
        for strip in model.project.strips
        for bank in strip._banks
    }
    for bank, wires in model.picks.no_room.items():
        found.append(
            finding(
                "strip-too-small",
                *dict.fromkeys(connection_at(w.connection) for w in wires),
                problem=f"{model.text(bank)} has no room for {count(len(wires), 'wire')}.",
                hint=_larger(accepts[bank]),
                level="warning",
            )
        )
    return found


def _larger(wires: float) -> str:
    """Return the hint for a bank that is too small and whose terminals each accept *wires*."""
    return (
        "make the bank larger, or write a larger wires= if the part accepts more; "
        f"each of its terminals accepts {count(int(wires), 'wire')}"
    )


def strips_alike(model: Model) -> list[Finding]:
    """Report bare strips that are wired to the same places, so the lock cannot tell them apart."""
    strips = {id(strip._rec): strip for strip in model.project.strips}
    return [
        finding(
            "bare-strip",
            *(el.where for el in alike),
            problem=f"These uses of {alike[0].text} are wired to the same places, so the lock cannot "
            "tell their terminals apart.",
            hint=strips[id(alike[0].device)]._use(" in each one"),
        )
        for alike in model.picks.alike
    ]


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
