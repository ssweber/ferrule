"""Checks on strips, cables and named screws: tags, and what each one connects to."""

from __future__ import annotations

from ferrule.checks._common import connection_at
from ferrule.connect import groups, side_name
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.parts import Through
from ferrule.resolve import Model
from ferrule.screws import UnfedScrew


def strip_tag(model: Model) -> list[Finding]:
    """Report each strip with terminals whose tag a device, or such a strip elsewhere, also has.

    A cable whose cores are named counts as such a strip. The wire list would
    show two ends with one name. Two strips in one location, and two cables,
    have a `duplicate-tag` finding from the recorder.
    """
    found = []
    strips = [strip._rec for strip in model.project.strips if strip._rec.parts]
    cables = [cable._rec for cable in model.project.cables]
    named = [rec for rec in cables if id(rec) in model.collected.used]
    recs = [*strips, *named]
    for i, rec in enumerate(recs):
        others = [s for s in recs[:i] if s.location is not rec.location]
        for other in [*model.project.devices, *others]:
            if other.tag == rec.tag:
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
    """
    col = model.collected
    links = [c for c in col.connections if c.a in col.terminals and c.b in col.terminals]
    place = groups([(c.a, c.b) for c in links])
    comb = groups([(c.a, c.b) for c in links if c.kind == "comb"])
    fed = {place(c.b) for c in col.connections if c.line and c.b in col.terminals}
    fed |= {place(n) for n in col.unresolved & col.terminals}
    landed = {comb(node) for _, node, _ in col.lands}
    found: dict[int, Finding] = {}
    taps = sorted(col.taps, key=lambda tap: (comb(tap[1]) in landed, _spot(tap[0].where)))
    for el, node in taps:
        if place(node) in found or place(node) in fed:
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
    makes two banks one.
    """
    col = model.collected
    comb = groups([(c.a, c.b) for c in col.connections if c.kind == "comb"])
    started = {comb(node) for _, node in col.taps}
    started |= {comb(node) for _, node, verb in col.lands if verb == "wire"}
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


def terminal_full(model: Model) -> list[Finding]:
    """Report each separate terminal that has more wires than it accepts."""
    col = model.collected
    found = []
    strips = model.project.strips
    for node, limit in col.limits.items():
        wires = [w.connection for w in model.wires if node in (w.connection.a, w.connection.b)]
        if len(wires) > limit:
            bare = col.bare.get(node)
            who = f"a bare {bare.text}" if bare else "the terminal"
            fix = (
                "name a terminal that accepts more"
                if bare
                and any(
                    n >= len(wires)
                    for s in strips
                    if s._rec is bare.device
                    for n in s._wires.values()
                )
                else f"write wires={len(wires)} in its Terminals(...) if the part accepts that many"
            )
            found.append(
                finding(
                    "terminal-full",
                    # Two wires of one row, or of one ret=, show one frame.
                    *dict.fromkeys(sorted((connection_at(c) for c in wires), key=_spot)),
                    problem=f"{model.text(node)} has {len(wires)} wires, and {who} "
                    f"accepts {limit}.",
                    hint=f"land a wire on another terminal, use a Bank for this point, or {fix}",
                )
            )
    return found


def strip_too_small(model: Model) -> list[Finding]:
    """Warn about each strip with too few separate terminals, and each bank with too little room."""
    found = []
    for rec, short in model.picks.no_free:
        found.append(
            finding(
                "strip-too-small",
                *(el.where for el in short),
                problem=f"{rec.tag} has no free terminal for {count(len(short), 'row')}.",
                hint="add terminals to the strip's list with Terminals(...)",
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
