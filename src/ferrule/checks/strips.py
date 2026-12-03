"""Checks on terminal strips: tags, and what feeds, starts from and lands on each terminal."""

from __future__ import annotations

from ferrule.checks._common import connection_at
from ferrule.connect import groups
from ferrule.declare import WIRES
from ferrule.findings import Finding, Where, count, finding, site
from ferrule.project import part_name
from ferrule.resolve import Model


def strip_tag(model: Model) -> list[Finding]:
    """Report each strip with terminals whose tag a device, or such a strip elsewhere, also has.

    The wire list would show two ends with one name. Two strips in one
    location have a `duplicate-tag` finding from the recorder.
    """
    found = []
    strips = [strip._rec for strip in model.project.strips if strip._rec.parts]
    for i, rec in enumerate(strips):
        others = [s for s in strips[:i] if s.location is not rec.location]
        for other in [*model.project.devices, *others]:
            if other.tag == rec.tag:
                token = f'"{rec.tag}"'
                found.append(
                    finding(
                        "duplicate-tag",
                        site(rec.where, token=token),
                        site(other.where, token=token),
                        problem=f"The tag {rec.tag} is declared twice.",
                        hint="give the strip a tag of its own, because wires name its terminals",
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
    limits = {col.pin(s._rec, f"[{n}]"): wires for s in strips for n, wires in s._wires.items()}
    # The build may put a bare strip on any of its separate terminals.
    least = {id(s._rec): min(s._wires.values()) for s in strips if s._wires}
    limits |= {n: least[id(e.device)] for n, e in col.bare.items() if id(e.device) in least}
    for node, limit in limits.items():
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
    for bank, wires in model.picks.no_room.items():
        found.append(
            finding(
                "strip-too-small",
                *dict.fromkeys(connection_at(w.connection) for w in wires),
                problem=f"{model.text(bank)} has no room for {count(len(wires), 'wire')}.",
                hint=f"make the bank larger; each of its terminals accepts {WIRES} wires",
                level="warning",
            )
        )
    return found


def strips_alike(model: Model) -> list[Finding]:
    """Report bare strips that are wired to the same places, so the lock cannot tell them apart."""
    return [
        finding(
            "bare-strip",
            *(el.where for el in alike),
            problem=f"These uses of {alike[0].text} are wired to the same places, so the lock cannot "
            "tell their terminals apart.",
            hint="name the terminal in each one, such as "
            + part_name(alike[0].device.tag, f"[{alike[0].device.separate[0]}]"),
        )
        for alike in model.picks.alike
    ]


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
