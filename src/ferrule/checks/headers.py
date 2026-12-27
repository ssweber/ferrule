"""The checks on the `Or` of a wire header: a point twice, a branch always closed, a jumper on the machine."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from itertools import dropwhile, zip_longest

from ferrule.checks._common import joined
from ferrule.declare import Rail
from ferrule.findings import Finding, finding, site
from ferrule.grammar import And, Or, code_of
from ferrule.hints import Code, Hint, code_list
from ferrule.ids import BankId, CoreId, TerminalId
from ferrule.movers import moved_in_panel
from ferrule.parts import Terminal
from ferrule.project import Element, Endpoint, Lines, Point, PowerBlock, Windows, WireBlock
from ferrule.resolve import Model


def _ors(model: Model) -> Iterator[tuple[Or, object]]:
    """Yield each `Or` of each wire header, with the item that the row writes after it, or None.

    An `Or` around another one comes before it. The last item of a header or
    of an `And` has None after it, and so does each branch of an `Or`.
    """

    def series(items: Sequence[object]) -> Iterator[tuple[Or, object]]:
        for item, after in zip_longest(items, items[1:]):
            if isinstance(item, And):
                yield from series(item.items)
            elif isinstance(item, Or):
                yield item, after
                for branch in item.branches:
                    yield from series([branch])

    def block(item: PowerBlock | WireBlock | Endpoint) -> Iterator[tuple[Or, object]]:
        if isinstance(item, Endpoint):
            return
        if isinstance(item, WireBlock):
            yield from series(item.header)
        for inner in item.body:
            yield from block(inner)

    for sheet in model.project.sheets:
        for power in sheet.body:
            yield from block(power)


def branch_twice(model: Model) -> list[Finding]:
    """Warn about each `Or` that lists the same rail or named point as two of its branches.

    `Or(T1, T1)` is allowed, and the sheet draws both branches. The second
    adds no path, so it is often a slip. A part listed twice is a
    `contact-twice` error instead.
    """
    found: list[Finding] = []
    for group, _ in _ors(model):
        seen: list[Rail | Point] = []
        for branch in group.branches:
            if not isinstance(branch, Rail | Point):
                continue
            if any(branch is other for other in seen):
                name = branch.name or "an unnamed point"
                found.append(
                    finding(
                        "branch-twice",
                        site(group.where, f"{name} is two branches of this Or"),
                        hint=f"if you meant another branch, write it in place of one {name}. "
                        "The second copy adds no path",
                        level="warning",
                    )
                )
            else:
                seen.append(branch)
    return found


def _closed(item: object) -> bool:
    """Say whether *item* is made only of terminals and cable cores, so that it never opens."""
    match item:
        case Element():
            return item.part is not None and isinstance(item.device.parts.get(item.part), Terminal)
        case Lines():
            return all(_closed(place) for place in item.places)
        case And():
            return bool(item.items) and all(_closed(inner) for inner in item.items)
        case Or():
            return bool(item.branches) and all(_closed(branch) for branch in item.branches)
    return False


def _text(item: Element | Lines | Windows | Rail | Point | Or | And) -> str:
    """Return *item* as the row wrote it."""
    match item:
        case Element():
            return item.text
        case Lines():
            return "(" + ", ".join(place.text for place in item.places) + ")"
        case Windows():
            return repr(item)
        case Rail() | Point():
            return item.name or "an unnamed point"
        case Or():
            return "Or(" + ", ".join(_text(inner) for inner in item.branches) + ")"
        case And():
            return "And(" + ", ".join(_text(inner) for inner in item.items) + ")"


def or_always_closed(model: Model) -> list[Finding]:
    """Warn about each `Or` whose every branch is only terminals or cable cores.

    No branch has a contact, so the `Or` never opens, as in
    `Or(TB[1, 2, 3], TB[4, 5, 6])`. The build joins the branches and the
    sheet draws the `Or` as written. A branch of terminals beside a branch
    with a part is the error `bypassed` instead, and a
    branch from a rail or a named point brings in another point, so an
    `Or` with either gets no warning. An `Or` inside another one that
    gets the warning is part of that warning.
    """
    found: list[Finding] = []
    inner: set[int] = set()
    for group, _ in _ors(model):
        if id(group) in inner or not _closed(group):
            continue
        inner |= {id(other) for branch in group.branches for other in _nested(branch)}
        names = list(dict.fromkeys(_text(branch) for branch in group.branches))
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        verb = "is" if len(names) == 1 else "are"
        found.append(
            finding(
                "or-always-closed",
                site(group.where, f"{listed} {verb} always closed, so this Or never opens"),
                hint="a branch of terminals or cores has no contact to open it. Put a contact "
                "in each branch, or write the terminals once, before or after the Or",
                level="warning",
            )
        )
    return found


def _nested(item: object) -> Iterator[Or]:
    """Yield each `Or` inside *item*, at any depth."""
    if isinstance(item, Or):
        yield item
        for branch in item.branches:
            yield from _nested(branch)
    elif isinstance(item, And):
        for inner in item.items:
            yield from _nested(inner)


def code_in(item: object, end: Code | None = None) -> Code:
    """Return *item* of a header as code. With *end*, each of its branches ends at that place too."""
    match item:
        case Or():
            return Code("Or(", code_list([code_in(branch, end) for branch in item.branches]), ")")
        case And(items=[*before, Or() | And() as last]):
            return Code("And(", code_list([*map(code_in, before), code_in(last, end)]), ")")
        case And():
            places = [*map(code_in, item.items)]
            if end is not None and places[-1] != end:
                places.append(end)
            return Code("And(", code_list(places), ")")
    # The code replaces the header, so it repeats the words of the file, such as `relays[0]`.
    code = item.words if isinstance(item, Element) else code_of(item)
    return code if end is None else Code("And(", code_list([code, end]), ")")


def or_jumpers(model: Model) -> Iterator[tuple[Or, object, list[int], dict[int, set[str]]]]:
    """Yield each `Or` whose branches meet at the devices, while the row goes on in another location.

    `wire(Or(LS1, LS2), TB.A)` puts a jumper from LS2 to LS1 on the machine,
    and one wire runs to TB.A in the panel. Each result has four parts: the
    `Or`, the item after it, the screws that the jumpers join, and the far end
    of each wire that goes on, with its locations.

    No location says that it is a panel. So a jumper in a location with a
    strip of its own does not count, and neither does one between contacts
    that something in a panel moves, as in `ferrule.chain`. The lead of a
    cordset has no screw for a jumper. A chain has the `chained` finding
    instead, unless it passes the screws of the `Or` first and then only the
    ends of the wires that go on.
    """
    nodes = model.collected.nodes
    strips = {strip._rec.tag: strip.location.name for strip in model.project.strips}
    contacts = {end: el for el, _, end in model.collected.passes}
    # The branches of an Or whose wires end at a node, and the far ends of the wires that leave it.
    # The wire from an Or inside another one is in both.
    met: dict[int, list[int]] = {}
    going: dict[int, list[int]] = {}
    for c, _ in model.wire_of:
        if c.kind == "or":
            met.setdefault(c.b, []).append(c.a)
        going.setdefault(c.a, []).append(c.b)

    def places(node: int) -> set[str]:
        """Return the location of *node*, or those that the wires from a core reach."""
        found, todo = set(), [node]
        for at in todo:
            rec, name = nodes[at].device, nodes[at].id
            if isinstance(name, CoreId):
                todo += [far for far in going.get(at, []) if far not in todo]
            elif isinstance(name, TerminalId | BankId):
                found.add(strips[name.tag])
            elif rec is not None and rec.location is not None:
                found.add(rec.location_name)
        return found

    def on_screw(node: int) -> bool:
        """Say whether *node* is a screw of a contact that nothing in a panel moves."""
        el, rec = contacts.get(node), nodes[node].device
        if el is None or el.part is None or rec is None or node in model.lead_of:
            return False
        return not moved_in_panel(el.device, el.part)

    seen: set[int] = set()
    for group, after in _ors(model):
        # An Or at the start of another Or leaves from the same screw. One note covers both.
        hubs = {n for n in model.collected.meets.get(id(group), []) if n is not None} - seen
        seen |= hubs
        here = {place for hub in hubs for place in places(hub)}
        ends = [far for hub in hubs for far in going.get(hub, [])]
        away = {end: to for end in ends if (to := places(end) - here)}
        screws = [hub for hub in sorted(hubs) if on_screw(hub)]
        for screw in screws:
            for far in met.get(screw, []):
                if far not in screws and places(far) == here and on_screw(far):
                    screws.append(far)
        chains = [chain.path for chain in model.chains if chain.hub in screws]
        past = {n for path in chains for n in dropwhile(screws.__contains__, path)}
        if here - set(strips.values()) and away and len(screws) > len(hubs):
            if past <= away.keys():
                yield group, after, screws, away


def chained_or(model: Model, hub: int, path: Iterable[int]) -> tuple[Or, object] | None:
    """Return the outermost `Or` that joins a screw of *path* to *hub*, and the item after it, or None."""
    wires = [c for c, _ in model.wire_of if c.b == hub and c.a in path]
    joins = {id(c.joins) for c in wires if c.joins is not None}
    return next(((group, after) for group, after in _ors(model) if id(group) in joins), None)


def bank_for_each(model: Model, group: Or, after: object, ends: Iterable[int]) -> Hint | None:
    """Return the fix that ends each branch of *group* at the bank that comes next, or None.

    *after* is the item after the `Or`, and *ends* the far ends of the wires
    that go on. Only a bank always has a terminal free for the wire of each
    branch, so there is no code when a wire goes on to another place.
    """
    strips = {strip._rec.tag for strip in model.project.strips}
    spots = after.places if isinstance(after, Lines) else [after]
    if not all(isinstance(model.collected.nodes[end].id, BankId) for end in ends):
        return None
    if not all(isinstance(spot, Element) and spot.device.tag in strips for spot in spots):
        return None
    end = code_in(after)
    return Hint("write ", code_in(group, end), " in place of this Or and ", end)


def or_jumpered(model: Model) -> list[Finding]:
    """Note each `Or` of `or_jumpers()`, with the code that runs a wire from each of its branches."""
    contacts = {end: el for el, _, end in model.collected.passes}
    found: list[Finding] = []
    for group, after, screws, away in or_jumpers(model):
        names = list(dict.fromkeys(contacts[screw].text for screw in screws))
        there = joined(sorted(set().union(*away.values())))
        here = contacts[screws[0]].device.location_name
        label = f"{joined(names)} are jumpered together in {here}, and share the wire to {there}"
        each = " for each line" if len(screws) > len(names) else ""
        fix = bank_for_each(model, group, after, away) or Hint(
            f"end each branch of this Or at a Bank in {there}{each}"
        )
        hint = Hint("for a wire from each, ", fix)
        found.append(finding("or-jumpered", site(group.where, label), hint=hint, level="info"))
    return found
