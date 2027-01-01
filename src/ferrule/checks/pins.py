"""Checks on pins and devices: unconnected pins, `.spare()` calls, and supplied links."""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Set
from dataclasses import dataclass

from ferrule.checks._common import (
    bond_text,
    connection_at,
    contact_use,
    contacts_like,
    joined,
    soft_starter_hint,
    source_text,
    sources_at,
    what_at,
)
from ferrule.checks.connectors import open_faces
from ferrule.checks.devices import blocks_on
from ferrule.checks.grounding import (
    ONE_FEED,
    ONE_LINE,
    left_to_earth,
    lines_to_ground,
    shorts_on_earth,
)
from ferrule.checks.strips import open_mates
from ferrule.collected import Connection, Node
from ferrule.connect import side_code, side_name, side_text
from ferrule.feeders import Past, supply_of
from ferrule.findings import Finding, Where, finding, site
from ferrule.groups import groups
from ferrule.hints import Code, Hint, Words, code_list, spread
from ferrule.ids import CoreId
from ferrule.markings import NOTE_HINT
from ferrule.model import Meet, Model, OtherStart
from ferrule.mount import pair
from ferrule.parts import Contact, Input, Through
from ferrule.project import (
    DeviceRec,
    Element,
    PowerBlock,
    RecordedProject,
    connect_earth,
    name_order,
    part_name,
)
from ferrule.spares import lead_notes, lead_of


def device_unused(model: Model) -> list[Finding]:
    """Report each device that nothing uses and no `.spare()` names.

    A device that borrows its tag gets no finding of its own when its lender
    gets one, because the hint's `.spare()` on the lender clears both. A
    device of a mount that fits no face has the finding of that mount.
    """
    misfits = pair(model.project.mounts).misfits
    return [
        finding(
            "device-unused",
            site(rec.where, "no row, .pin() or cable uses it"),
            hint=Hint(
                "use it in a row, or declare ",
                Code(rec.row_code, ".spare()"),
                " if it is installed and not wired",
            ),
        )
        for rec in model.project.devices
        if not _checked(model, rec)
        and (rec.lender is None or _checked(model, rec.lender))
        and id(rec) not in misfits
    ]


def spare_connected(model: Model) -> list[Finding]:
    """Report each pin that `.spare()` names and a wire or a cable of the drawing reaches.

    A join inside the device puts a pin on a point with no wire to it. That
    pin is a spare, so `.spare()` may name it. A jumper that a device type
    adds, such as the link of a transformer's tap or an overload's
    single-phase jumper, is a wire, and the build numbers it and lists it.
    The drawing can't remove it, so `.spare()` may name a pin that only
    such jumpers reach.
    """
    found = []
    for rec in model.project.devices:
        if not _checked(model, rec):
            continue
        for name in rec.pins:
            node = model.collected.pin(rec, name)
            decl = model.spared.get(node)
            if decl is not None and node in model.drawn_to:
                at, token = decl.places.get(name, (decl.where, f'"{name}"'))
                found.append(
                    finding(
                        "spare-connected",
                        site(at, f"{rec.pin_text(name)} is connected", token),
                        hint=f"remove {rec.written(name)} from .spare(), or remove its connection",
                    )
                )
    landed = {n for wire in model.wires for n in (wire.connection.a, wire.connection.b)}
    for cable in model.project.cables:
        for spare in cable._spares.values():
            if model.collected.pins.get((id(cable._rec), spare.part)) in landed:
                name = part_name(cable.tag, spare.part)
                found.append(
                    finding(
                        "spare-connected",
                        site(spare.where, f"{name} is connected", spare.token),
                        hint=f"remove {spare.token} from .spare(), or remove the core from its row",
                    )
                )
    return found


def spare_notes(model: Model) -> list[Finding]:
    """Report each `note=` on a pin that is no conductor, and each second note of a lead.

    A `.spare()` on a device can give a note to a flying lead of a cordset,
    by the lead or by the sensor's pin that the lead goes to
    (`ferrule.spares`). `Cable.spare()` and `Strip.spare()` report their own
    mistakes as the project records.
    """
    found = []
    first = lead_notes(model.project)
    for decl in model.project.spare_decls:
        if decl.note is None:
            continue
        leads = {pin: lead_of(decl.device, pin) for pin in decl.pins}
        wrong = [decl.device.pin_text(pin) for pin, lead in leads.items() if lead is None]
        if wrong:
            label = f"{joined(wrong)} {'takes' if len(wrong) == 1 else 'take'} no note"
            found.append(finding("spare-note", site(decl.where, label, "note="), hint=NOTE_HINT))
        for pin, lead in leads.items():
            if lead is None:
                continue
            note, before = first[id(lead[0]), lead[1]]
            if note != decl.note:
                found.append(
                    finding(
                        "spare-note",
                        site(decl.where, f'the note "{decl.note}"', "note="),
                        site(before.where, f'the note "{note}"', "note="),
                        problem=f"{decl.device.pin_text(pin)} has two notes, and the pages print "
                        "the first one.",
                        hint="give the lead one note",
                    )
                )
    return found


def unconnected_pins(model: Model) -> list[Finding]:
    """Report each pin that nothing connects and nothing makes a spare.

    A contact set that no row uses is spare without a `.spare()`
    (`Model.spares`).

    The load side of a part that a row feeds and no `power()` starts from has
    a `not-started` finding, which covers the parts mounted on it too. The
    pins of a pre-made cable's open end have `cable-open` or
    `cordset-missing` (`ferrule.checks.connectors`). When a row starts from
    one side of a pole and nothing connects either side, the `not-fed`
    finding names both pins (`ferrule.checks.strips`).
    """
    spares = set(model.spares)
    not_started = {node for _, load in _not_started(model) for node in load.pins}
    mates = set(open_mates(model).values())
    found = []
    for rec in model.project.devices:
        if not _checked(model, rec):
            continue
        open_pins = {pin for face in open_faces(rec) for pin in rec.attach[face].pins}
        for name in rec.pins:
            node = model.collected.pin(rec, name)
            if (
                name in open_pins
                or node in model.connected
                or node in model.unresolved
                or node in model.spared
                or node in not_started
                or node in mates
                or model.id(node) in spares
            ):
                continue
            found.append(_unconnected(model.project, rec, name))
    return found


def _unconnected(project: RecordedProject, rec: DeviceRec, name: str) -> Finding:
    pin = rec.pins[name]
    device = rec.row_code
    spare = Code(device, f".spare({json.dumps(rec.written(name), ensure_ascii=False)})")
    what = f" ({pin.function})" if pin.function else ""
    port = next(
        (k for k, part in rec.parts.items() if part.role == "Port" and name in part.pin_names),
        None,
    )
    if port is not None:
        hint = Hint(
            "connect it with a cable, ",
            Code('Cable("name", ends=(', device, f".{port}, ...))"),
            ", or declare ",
            spare,
            " if nothing plugs into it",
        )
    elif pin.function == "Earth":
        connect = connect_earth(project, device)
        hint = Hint("connect it with ", connect, "; an earth pin can't be a spare")
    else:
        key = pin.function or json.dumps(rec.written(name), ensure_ascii=False)
        hint = Hint(
            "connect it in a row, or declare ",
            Code(device, f".pin({key}, point)"),
            ", or ",
            spare,
            " if it stays unwired",
        )
        if rec.boxed:
            # A box tells its cores from its screws by their names (`DeviceRec.loose`).
            lead = Code("leads = {", json.dumps(name, ensure_ascii=False), ': "GRY"}')
            words = f". If it is a core of the cable, state its color in the class {rec.type}: "
            hint = Hint(hint, words, lead)
    return finding(
        "unconnected-pin",
        site(rec.where, f"{rec.pin_text(name)}{what} is unconnected"),
        hint=hint,
    )


def screw_full(model: Model) -> list[Finding]:
    """Warn about each device screw that has more wires than it accepts.

    It counts the wires of the wire list. So a supplied link is no wire. It does not count a
    wire that the wire list starts at a supply's name, such as 24vdc, on
    that supply's screw. A pin of a Port holds no loose wire, so this check
    skips it.
    """
    nodes = model.collected.nodes
    on: dict[int, list[Connection]] = {}
    for wire in model.wires:
        for end in (wire.connection.a, wire.connection.b):
            if nodes[end].kind == "pin":
                on.setdefault(end, []).append(wire.connection)
    found = []
    for node in sorted(on, key=lambda n: name_order(model.text(n))):
        wires, rec, name = on[node], nodes[node].device, nodes[node].pin
        assert rec is not None and name is not None
        pin = rec.pins[name]
        if len(wires) <= pin.accepts or rec.plugged(name):
            continue
        kind, label = pin.function or "Pin", json.dumps(name, ensure_ascii=False)
        # You can't edit a type that ferrule ships, so the hint names a subclass of it.
        where = f"a subclass of {rec.type}" if rec.shipped else f"the type {rec.type}"
        # One wire that starts at another screw is enough only for a screw with one wire too many.
        one_over = len(wires) == pin.accepts + 1
        land, room = "wires", _screws_with_room(model, node, on) if one_over else []
        start = (
            Hint("start one of the wires at another screw, such as ", _code(room[0]), ", ")
            if room
            else ""
        )
        returns = {c.b if c.a == node else c.a for c in wires if c.kind == "ret"}
        if returns:
            # A chain() wires no returns.
            land, start = "returns", ""
            pins = [nodes[n] for n in returns if nodes[n].kind == "pin"]
            others = [n for n in pins if room and n.device is not room[0].device]
            if others:
                last = max(others, key=lambda n: n.key)
                assert last.device is not None and last.pin is not None
                pin_text = json.dumps(last.device.written(last.pin), ensure_ascii=False)
                call = Code(last.device.row_code, f".pin({pin_text}, ", _code(room[0]), ")")
                start = Hint("write a jumper, such as ", call, " for one of them, ")
        found.append(
            finding(
                "screw-full",
                # Two wires of one row, or of one ret=, show one frame.
                *dict.fromkeys(sorted((connection_at(c) for c in wires), key=_spot)),
                problem=f"{model.text(node)} has {len(wires)} wires, and the screw accepts "
                f"{pin.accepts}.",
                hint=Hint(
                    *_way_out(model, node, wires),
                    f"land the {land} on a Bank, ",
                    start,
                    "or write ",
                    Code(f"{kind}({label}, wires={len(wires)})"),
                    f" in {where} if the screw accepts that many",
                ),
                level="warning",
            )
        )
    return found


def _way_out(model: Model, node: int, wires: list[Connection]) -> tuple[Words, ...]:
    """Return the words of a hint that say which `chain()` leaves the screw *node* room for *wires*.

    There are none when no `chain()` can do that in each order of its rows.
    """
    rec, pin = model.collected.nodes[node].device, model.collected.nodes[node].pin
    assert rec is not None and pin is not None
    over = len(wires) - rec.pins[pin].accepts
    rows = [c for c in wires if c.kind == "row" and c.a == node and c.chain is None]
    drawn = [c for c, _ in model.wire_of if c.kind == "row" and c.place is not None]
    count = Counter(end for w in model.wires for end in {w.connection.a, w.connection.b})

    def fits(links: list[Connection], others: list[Connection]) -> bool:
        # A chain leaves one of the wires of *links* on the screw. *others* has every wire of
        # the rows. If a row also lands on this device, a chain could put its wire back on the
        # full screw.
        return len(links) > over and not any(
            c.windows
            or model.collected.nodes[c.b].device is rec
            or loose(model, c.b)
            or count[c.b] >= _accepts(model, c.b)
            for c in others
        )

    for block in model.project._blocks:
        # A power() can't be in a chain().
        places = {row.where for row in block.body if not isinstance(row, PowerBlock)}
        here = [c for c in rows if c.place is not None and c.place.where in places]
        started = {c.place.where for c in here if c.place is not None}
        inside = [c for c in drawn if c.place is not None and c.place.where in started]
        # The rows of a loop stand on one line of the file.
        if sum(row.where in started for row in block.body) > 1 and fits(here, inside):
            which = "these rows"
            if len(here) < sum(c.a == node for c in wires):
                which = f"the rows to {joined([model.text(c.b) for c in here])}"
            how = " block, which wires them from screw to screw, "
            return (f"put {which} in a ", Code("chain()"), how)
    for group in {c.row_or for c in rows if c.row_or is not None}:
        inside = [c for c in drawn if c.row_or == group]
        if fits([c for c in rows if c.row_or == group], inside):
            code = Code("with wire(...), chain(), wire(Or(...)): ...")
            return ("start the Or in a ", Code("chain()"), " of its own, as in ", code, ", ")
    return ()


def loose(model: Model, node: int) -> bool:
    """Say whether *node* is a factory lead or the core of a cable. Neither has a screw."""
    at = model.collected.nodes[node]
    return isinstance(at.id, CoreId) or (at.device is not None and at.pin in at.device.conductors)


def chain_lead(model: Model) -> list[Finding]:
    """Warn about each wire of a `chain()` that starts at a factory lead or the core of a cable."""
    return [
        finding(
            "chain-lead",
            connection_at(c),
            problem=f"The chain() starts a wire at {model.text(c.a)}, which has no "
            "screw for a second wire.",
            hint="take the row that lands there out of the chain(), or start that row with a Bank",
            level="warning",
        )
        for c, _ in model.wire_of
        if c.first is not None
        and loose(model, c.a)
        # `screw_full` reports a lead that accepts one wire.
        and _accepts(model, c.a) > 1
    ]


def _accepts(model: Model, node: int) -> float:
    """Return how many wires the screw or the terminal *node* accepts. A bank has no limit."""
    at = model.collected.nodes[node]
    if at.device is not None and at.pin is not None:
        return at.device.pins[at.pin].accepts
    return model.collected.limits.get(node, math.inf)


def jumpered(model: Model) -> list[Finding]:
    """Report the devices of one location that the build joins with jumpers (jumpers.py).

    Each finding is for one screw in another location that the devices feed. It points at the
    row of the first wire that moved.
    """
    found = []
    for each in model.jumpered:
        hub, start = model.text(each.hub), model.collected.nodes[each.feeder]
        assert start.device is not None and start.pin is not None
        joins = " and ".join(joined([*map(model.text, run)]) for run in each.runs)
        found.append(
            finding(
                "jumpered",
                connection_at(each.first.connection),
                problem=f"The build joins {joins} with jumpers, so one wire goes out to {hub}.",
                hint=Hint(
                    "to give a device a wire of its own, start that wire at the device's screw, "
                    "such as with ",
                    Code("power(", start.device.screw_code(start.pin), ")"),
                ),
                level="info",
            )
        )
    return found


def _screws_with_room(model: Model, node: int, on: dict[int, list[Connection]]) -> list[Node]:
    """Return the screws that a wire from *node* reaches and that have room for one more.

    They are in the order of the devices, so the hint does not depend on the order of the rows.
    """
    nodes = model.collected.nodes
    found = []
    for c in on[node]:
        far = nodes[c.b if c.a == node else c.a]
        rec, name = far.device, far.pin
        if far.kind != "pin" or rec is None or name is None or rec.plugged(name):
            continue
        if len(on[far.index]) + 1 <= rec.pins[name].accepts:
            found.append(far)
    return sorted(found, key=lambda n: n.key)


def _code(screw: Node) -> Code:
    """Return how a row names *screw*, as in `power(R1["A1"])`."""
    assert screw.device is not None and screw.pin is not None
    return screw.device.screw_code(screw.pin)


def link_left_out(model: Model) -> list[Finding]:
    """Report each supplied link that a jumpered `.pin()` does not use."""
    return [
        finding(
            "link-left-out",
            site(
                what_at(link.decl),
                f"{link.pins[0]} and {link.pins[1]} are not jumpered together",
            ),
            hint=f"leave the supplied link {link.pins[0]}-{link.pins[1]} out when you fit "
            "the jumpers",
            level="info",
        )
        for link in model.links
        if not link.fitted and link.decl is not None and not link.lost
    ]


def contact_twice(model: Model) -> list[Finding]:
    """Report each part of a device that a second row uses.

    A part that one row feeds is in that row. Any number of `power()` blocks
    can start from it. A part that a row passes through is in that row, and a
    `power()` on it is a second row.

    `feed()` rows from different contactors may feed one part (`Model.shared`).

    A block that the build dropped connects nothing and has its own finding, so this check skips it.
    """
    col = model.collected
    found = []
    first: dict[tuple[int, str | None, bool], Element] = {}
    feeds = {id(el) for el in col.feeds}
    fed = {_side(el) for el in col.feeds}
    passed = {_side(el) for el in col.uses if id(el) not in feeds}
    # A power() on a part that a row passes through, and that no feed() names.
    started: dict[tuple[int, str | None, bool], Element] = {}
    for el in col.starts:
        if _side(el) not in fed:
            started.setdefault(_side(el), el)
    offered: set[tuple[int, str | None, bool]] = set()
    for el in [*col.uses, *started.values()]:
        if el.device.parts_on_host and col.dropped(el.device):
            continue
        if _side(el)[:2] in model.project.sideless:
            continue
        # Only power() names this side, so there is no second row.
        if el is started.get(_side(el)) and _side(el) not in first:
            continue
        earlier = first.setdefault(_side(el), el)
        if earlier is el or {id(el), id(earlier)} <= model.shared:
            continue
        text, side = side_text(el), side_code(el.device, el.part or "", el.nc)
        another = _another_contact(model, el, offered)
        if _side(el) not in fed:
            hint = Hint(
                another,
                ", or end the first wire header at ",
                side,
                ", name that point with `as NAME`, and start this row from power(NAME)",
            )
        elif _side(el) not in passed:
            hint = Hint("feed ", side, " from one row only, or ", another)
        else:
            hint = Hint(
                another,
                ", or keep one feed() and start the other rows from ",
                Code("power(", side, ")"),
            )
        found.append(
            finding(
                "contact-twice",
                el.where,
                earlier.where,
                problem=f"{text} is used in two rows, and a part can be in one row only.",
                hint=hint,
            )
        )
    return found


def _another_contact(
    model: Model, el: Element, offered: set[tuple[int, str | None, bool]]
) -> Words:
    """Return the words that name a contact to use in place of *el*, or a way to add one.

    *offered* holds the contacts that the hints name so far. No two hints
    name one contact, because each row needs a contact of its own.
    """
    host, name = el.device.named_part(el.part or "")
    if el.part is None or not isinstance(el.device.parts[el.part], Contact):
        return "use another part"
    for side in contacts_like(host, {(el.device, el.part, el.nc)}):
        key = (id(side.owner), side.part, side.nc)
        use = "used" if key in offered else contact_use(model, side)
        if use != "used":
            offered.add(key)
        match use:
            case "free":
                return Hint("use ", side.code, " here")
            case "spare":
                return Hint("take ", side.code, " out of .spare() and use it here")
    if name.split("[")[0] in host.contacts and _takes_a_block(host):
        return Hint("mount a contact block on ", host.code, " for one more contact")
    return "use another part"


def _takes_a_block(host: DeviceRec) -> bool:
    """Say whether another contact block fits *host*, or the back of a block that is mounted on it.

    A contact block goes on a face with no pins, such as the front of a
    contactor. Once a block is there, only a free face of the same kind takes
    another, because other faces take other things, such as a mechanical
    interlock. A stack as deep as the face allows (`Attach(stack=...)`) takes
    no more.
    """
    free: set[str] = set()
    taken: set[str] = set()
    stack = [host]
    for rec in stack:
        for name, face in rec.attach.items():
            if face.plug or face.pins:
                continue
            on = rec.partner(name)
            if on is None:
                free.add(face.kind)
            elif on.parts_on_host:
                taken.add(face.kind)
                if face.stack is None or len(blocks_on(rec, name)) < face.stack:
                    stack.append(on)
    return bool(free & taken if taken else free)


def not_started(model: Model) -> list[Finding]:
    """Report each side of a part that a row feeds and no `power()` starts from.

    `feed()` and `power()` name the same side of a changeover contact. When
    `power()` starts from both sides, one feed by either name is enough.
    """
    col = model.collected
    fed = {_side(el) for el in col.feeds}
    started = {_side(el) for el in col.starts}
    found = []
    for el, load in _not_started(model):
        device, part, nc = _side(el)
        text = side_text(el)
        other = (device, part, not nc)
        if other in started and other not in fed:
            right = side_name(el.device, part or "", not nc)
            problem = f"power() starts only from {right}, and this feed() names {text}."
            hint = Hint("write ", Code("feed(", side_code(el.device, part or "", not nc), ")"))
        else:
            problem = f"No power() starts from {text}."
            start = Code("power(", side_code(el.device, part or "", nc), ")")
            through = (
                f", and pass through {joined(load.through)} in a wire() header"
                if load.through
                else ""
            )
            hint = Hint("start a row from it with ", start, through)
            unused = _spare_codes(model, load)
            if unused:
                spares = spread(unused, last=" and ")
                hint = Hint(hint, ", or declare ", spares, " if its load side is left open")
        found.append(finding("not-started", el.where, problem=problem, hint=hint))
    return found


def _not_started(model: Model) -> list[tuple[Element, _LoadSide]]:
    """Return the first feed of each side that is never started, and what its load side leads to.

    It leaves out a contact that a row names without a side (`contact-side`).
    It leaves out a side that `.spare()` leaves open, or that a `.pin()`
    connects. It also leaves out a side that another finding covers: its load
    pins lose a connection, a `wire()` header names it, or a `power()` on the
    device, or on a device mounted on it, can't start.
    """
    col = model.collected
    feeds = {id(el) for el in col.feeds}
    started = {_side(el) for el in col.starts}
    passed = {_side(el) for el in col.uses if id(el) not in feeds}
    failed = {id(el.device) for el in col.failed_starts}
    found: dict[tuple[int, str | None, bool], tuple[Element, _LoadSide]] = {}
    for el in sorted(col.feeds, key=lambda el: _spot(el.where)):
        if _side(el) in started | passed or _side(el)[:2] in model.project.sideless:
            continue
        if el.device.parts_on_host and col.dropped(el.device):
            continue
        load = _load_side(model, el)
        if failed & {id(el.device), *(id(col.nodes[n].device) for n in load.pins)}:
            continue
        if load.open:
            found.setdefault(_side(el), (el, load))
    return list(found.values())


@dataclass(frozen=True)
class _LoadSide:
    """What the load side of a fed part leads to.

    `pins` are the pins from the load side to the ends, through the poles of
    the parts mounted there. `through` names those parts. `open` are the ends
    that no `.spare()`, `.pin()` or other finding accounts for.
    """

    pins: frozenset[int]
    through: list[str]
    open: list[int]


def _load_side(model: Model, el: Element) -> _LoadSide:
    """Follow the load side of the part that *el* feeds to its ends.

    The walk goes through mounting, jumpers and `Joins`. Pins that these tie
    together count as one pin.
    """
    col = model.collected
    tied = groups([(c.a, c.b) for c in col.connections if c.kind in ("mount", "jumper", "join")])
    members: dict[int, set[int]] = {}
    for c in col.connections:
        if c.kind in ("mount", "jumper", "join"):
            members.setdefault(tied(c.a), set()).update((c.a, c.b))
    load = list(dict.fromkeys(end for used, _, end in col.passes if used is el))
    declared = {
        col.pin(decl.device, name) for decl in model.project.pin_decls for name in decl.pins
    }
    walk = list(load)
    pins = set(load)
    through: list[str] = []
    ends: list[int] = []
    for node in walk:
        same = members.get(tied(node), {node})
        pins |= same
        on = [(a, b) for a, b in col.poles if a != node and tied(a) == tied(node)]
        if declared & same:
            # The `.pin()` connects this pole. Pins past it have findings of their own.
            continue
        if not on:
            # A `.spare()` must name every pin of the device that the end ties together.
            rec = col.nodes[node].device
            ends += sorted(n for n in same if col.nodes[n].device is rec)
        for a, b in on:
            pins |= {a, b}
            if b not in walk:
                walk.append(b)
            text = _pole_text(col.nodes[a].device, {col.nodes[a].pin, col.nodes[b].pin})
            if col.nodes[a].device is not el.device and text not in through:
                through.append(text)
    covered = model.spared.keys() | model.unresolved
    if set(load) <= covered:
        ends = []
    return _LoadSide(frozenset(pins), through, [n for n in dict.fromkeys(ends) if n not in covered])


def _pole_text(rec: DeviceRec | None, pole: set[str | None]) -> str:
    """Return the name that rows use for the Through part of *rec* with the pins of *pole*."""
    assert rec is not None
    return next(
        rec.part_text(name)
        for name, part in rec.parts.items()
        if isinstance(part, Through) and pole <= set(part.pin_names)
    )


def _spare_codes(model: Model, load: _LoadSide) -> list[Code]:
    """Return each `.spare()` that leaves *load* open, or nothing when a wire reaches an end."""
    if any(n in model.wired for n in load.open):
        return []
    names: dict[Code, list[str]] = {}
    for n in load.open:
        node = model.collected.nodes[n]
        assert node.device is not None and node.pin is not None
        pin = json.dumps(node.device.written(node.pin), ensure_ascii=False)
        names.setdefault(node.device.row_code, []).append(pin)
    return [Code(device, ".spare(", code_list(pins), ")") for device, pins in names.items()]


def rows_joined(model: Model) -> list[Finding]:
    """Report the rows that the build left out because they would join two circuits.

    Two rows that name the same side of a part have a `contact-twice`
    finding. When those pairs are the only ones that disagree, this check
    reports nothing. A row on a pole whose two sides the device ties together
    has a `bypassed` finding, and it counts only against a row that has none.
    Rows that `Feeders` refused always get a finding. Rows that meet at
    several poles make one finding. Rows of `supplies_meet` stand and get a warning.
    """
    meets: dict[frozenset[int], list[tuple[Meet, list[_Arrival]]]] = {}
    for meet in [*model.meets, *model.supplies_meet]:
        arrivals = _arrivals(model, meet)
        pairs = [(a, b) for i, a in enumerate(arrivals) for b in arrivals[:i]]
        differ = any(a.circuit != b.circuit and not _reported(a, b) for a, b in pairs)
        if meet.decided or differ:
            meets.setdefault(frozenset(a.row for a in arrivals), []).append((meet, arrivals))
    return [_rows_joined(model, same) for same in meets.values()]


@dataclass(frozen=True)
class _Arrival:
    """A circuit that reaches a line side, and what brings it there.

    `row` identifies the row or `.pin()`, or the Source pin that the device
    ties to the line side. Two rows on one source line have different ones.
    `where` is None for a Source pin. `element` is the part that a line-side
    row lands on. `bridged` is True when the device ties that part's two sides.
    """

    circuit: int
    row: int
    where: Where | None
    element: Element | None = None
    bridged: bool = False


def _arrivals(model: Model, meet: Meet) -> list[_Arrival]:
    """Return what brings each circuit to the place of *meet*, in the order of the files."""
    col = model.collected
    nodes = col.nodes
    # `contact-twice` does not apply to a terminal or a load, so leave its element out.
    arrivals = [
        _Arrival(
            circuit,
            id(next(x for x in (c.element, c.joins, c.decl, c) if x is not None)),
            c.where,
            c.element if c.line and c.b not in col.terminals else None,
            _bridged(model, c),
        )
        for circuit, c in zip(meet.numbers, meet.rows, strict=True)
    ]
    for other in meet.others:
        c = _brings(model, other)
        if c is None:
            arrivals.append(_Arrival(other.circuit, id(nodes[other.node]), None))
        else:
            arrivals.append(_Arrival(other.circuit, id(c.element or c.decl or c), _at(c)))
    return sorted(arrivals, key=lambda a: _spot(a.where) if a.where is not None else ("", 0, 0))


def _bridged(model: Model, row: Connection) -> bool:
    """Say whether the device ties the two sides of the pole that *row* lands on."""
    col = model.collected
    el = row.element
    part = el.device.parts.get(el.part or "") if el is not None else None
    if el is None or not isinstance(part, Through):
        return False
    tied = groups([(c.a, c.b) for c in col.connections if c.kind in ("mount", "jumper")])
    poles = [
        [col.pin(el.device, pin.name) for pin in p] for p in (part.nc if el.nc else part.poles)
    ]
    return all(tied(p[0]) == tied(p[1]) for p in poles if row.b in p)


def _brings(model: Model, other: OtherStart) -> Connection | None:
    """Return the first row or `.pin()` in the files that brings *other* to its pins, or None.

    It lands on one of them, or it reaches the line side of a pole whose load
    pin is one of them.
    """
    col = model.collected
    inside = ("mount", "jumper", "join")
    tied = groups([(c.a, c.b) for c in col.connections if c.kind in inside])
    pins: Set[int] = other.pins
    lands = [c for c in col.connections if c.kind == "row" and not c.line and c.b in pins]
    seen: set[int] = set()
    while not lands:
        lines = {tied(a) for a, b in col.poles if b in pins} - seen
        if not lines:
            return None
        seen |= lines
        pins = {n.index for n in col.nodes if tied(n.index) in lines}
        lands = [c for c in col.connections if c.kind not in inside and c.b in pins]
    return min(lands, key=lambda c: (_spot(_at(c)), col.nodes[c.b].key))


def _at(c: Connection) -> Where:
    return (c.decl.target_at if c.decl is not None else None) or c.where


def _rows_joined(model: Model, meets: list[tuple[Meet, list[_Arrival]]]) -> Finding:
    """Return the one finding for *meets*, with a frame at the first row of each circuit."""
    nodes = model.collected.nodes
    frames: dict[int, Where] = {}
    for _, arrivals in meets:
        seen: set[int] = set()
        for a in arrivals:
            if a.where is not None and a.circuit not in seen:
                seen.add(a.circuit)
                frames[a.row] = a.where
    at = sorted(frames.values(), key=_spot)
    in_or = all(c.kind == "or" for m, _ in meets for c in m.rows)
    parallel = [m for m, _ in meets if m.outputs]
    if parallel:
        texts = [
            f"{joined([side.text for side in m.outputs])} are solid-state outputs, and "
            f"{'this Or' if in_or else _meeting_place(model, [m])} would join them in parallel."
            for m in parallel
        ]
        problem = " ".join(sorted(texts, key=name_order))
        hint = "land each output on a place of its own, such as an input or a relay coil"
        if all(side.of_plc for m in parallel for side in m.outputs):
            hint = "land one output here, and combine the outputs in the PLC program"
        return finding("rows-joined", *at, problem=problem, hint=hint)
    pin = _meeting_place(model, [m for m, _ in meets])
    past = [(m, m.past) for m, _ in meets if m.past is not None]
    if len(past) == len(meets):
        return _wire_past_parts(model, at, past)
    terminals = any(c.b in model.collected.terminals for m, _ in meets for c in m.rows)
    soft = model.supplies_meet
    # The message names one pin of a load, so it names only the sources that meet there.
    shown = [m for m, _ in meets if terminals or _meeting_place(model, [m]) == pin]
    ends = {n for m in shown for c in m.rows for n in soft.get(m, sources_at(model, c.a))}
    names = joined(sorted({source_text(model, n) for n in ends}, key=name_order))
    points = names if len({supply_of(nodes[n]) for n in ends}) > 1 else "different points"
    warn = all(m in soft for m, _ in meets)
    who, place = ("The branches", "this Or") if in_or else ("These lines", pin)
    problem = f"{who} come from {points}, and {place} {'can' if warn else 'would'} connect them."
    if warn:
        els = [c.element for m, _ in meets for c in m.rows if c.element is not None]
        read = any(isinstance(el.device.parts.get(el.part or ""), Input) for el in els)
        own = "a terminal" if terminals else "an input" if read else "a load"
        first = f"give each supply {own} of its own"
        if in_or:
            first = "start the branches from one supply"
        hint = f"{first}, or use contacts of one device that are never closed together"
        return finding("supplies-meet", *at, problem=problem, hint=hint, level="warning")
    if in_or:
        hint = "start the branches from one point"
        return finding("rows-joined", *at, problem=problem, hint=hint)
    fix = "use a part with a line side of its own"
    if all(m.decided for m, _ in meets):
        fix = "give each a load of its own"
    if terminals:
        fix = "land them on terminals or cores that nothing joins"
    others = [o.node for m, _ in meets for o in m.others]
    if len(frames) == 1 and others and not terminals:
        source = min(others, key=lambda n: nodes[n].key)
        problem = (
            f"This row comes from another point than {model.text(source)}, and {pin} would "
            "connect them."
        )
    hint = f"start these lines from one point, or {fix}"
    hint += soft_starter_hint(model, [c.a for m, _ in meets for c in m.rows])
    grounding = _grounding(model, [c for m, _ in meets for c in m.rows], pin)
    return finding("rows-joined", *at, problem=problem, hint=grounding or hint)


def _wire_past_parts(model: Model, at: list[Where], meets: list[tuple[Meet, Past]]) -> Finding:
    """Return the finding for each of *meets*, where a wire leads past parts in series."""
    texts: list[str] = []
    parts: list[str] = []
    for meet, past in meets:
        names = [*dict.fromkeys(side.text for side in past.parts)]
        parts += [name for name in names if name not in parts]
        start, place = model.text(past.start), _meeting_place(model, [meet])
        opens = "it opens" if len(names) == 1 else "they open"
        # The place can be two terminals that a row joins, as in "TB:9 and TB:10".
        stays = "stay" if " and " in place else "stays"
        texts.append(
            f"A wire connects {start} to {place} around {joined(names)}, "
            f"so {place} {stays} on {start} when {opens}."
        )
    wires = "that wire" if len(texts) == 1 else "those wires"
    row = "branch" if all(c.row_or is not None for m, _ in meets for c in m.rows) else "row"
    return finding(
        "rows-joined",
        *at,
        problem=" ".join(sorted(texts, key=name_order)),
        hint=f"remove {wires}, or the {row} through {joined(parts)}",
    )


def _grounding(model: Model, rows: list[Connection], place: str) -> Hint | None:
    """Return the hint for a line that a panel may ground, on *place* of a ground row, or None.

    The two lines are two points, so the terminal can't join them. A row
    that ends on the earth rail and passes no terminal of another ground row
    grounds the line. The hint is a fixed sentence when that would short a
    supply, or when the terminal serves a load, which would then return
    through earth.
    """
    lines = lines_to_ground(model, rows)
    if lines is None:
        return None
    rail, others = lines
    if shorts_on_earth(model, others):
        return Hint(ONE_LINE)
    if not all(left_to_earth(model, c.b, rows) for c in rows):
        return Hint(ONE_FEED)
    its, it = ("its row", "it") if len(others) == 1 else ("each row", "them")
    end = f"to ground {joined([bond_text(model, n) for n in others])}, end {its} with "
    rest = f", and leave {place} out of {it}. Remove the row to {place} if nothing else uses it"
    return Hint(end, Code("feed(", rail.code, ")"), rest)


def _meeting_place(model: Model, meets: list[Meet]) -> str:
    """Return the name of the terminals that the rows of *meets* land on, or of the first pin."""
    col = model.collected
    # Of a wire to a source, name the pin that it comes from.
    sources = {n.index for n in col.nodes if n.source or n.kind == "supply"}
    on = {c.a if c.b in sources else c.b for meet in meets for c in meet.rows}
    # Lines that land on several terminals meet through a comb or a row between them. Rows that
    # meet on a bank, whether they name the bank or its terminals, meet on its bar, so the text
    # names the bank once.
    terminals = {col.bar(n) for n in on & col.terminals}
    if terminals:
        return joined(sorted((model.text(n) for n in terminals), key=name_order))
    return model.text(min(on, key=lambda n: col.nodes[n].key))


def paths_meet(model: Model) -> list[Finding]:
    """Warn about each place of terminals that rows reach by different paths from one wire."""
    found = []
    for meet in model.paths_meet:
        places = sorted({c.b for c in meet.rows}, key=lambda n: name_order(model.text(n)))
        texts = []
        for path in meet.paths:
            names, node = [], meet.start
            for way in path:
                assert way.start is not None
                names += [*_terminals(model, node, [way.start]), way.name]
                node = way.to
            texts.append(", ".join(names + _terminals(model, node, places)))
        count = f"More than {len(texts)}" if meet.more else str(len(texts))
        to = joined([model.text(n) for n in places])
        problem = f"{count} paths from {meet.name} lead to {to}: {' / '.join(sorted(texts))}"
        hint = (
            "if these are one circuit, an Or can state it in one row. If not, land the rows on "
            "terminals or cores that nothing joins"
        )
        if len(poles := meet.poles) > 1:
            ends = joined(sorted((model.text(n) for n in poles), key=name_order))
            hint = f"feed the line sides of {ends} from one point, or land each on its own terminal"
        frames = sorted({c.where for c in meet.rows}, key=_spot)
        found.append(finding("paths-meet", *frames, problem=problem, hint=hint, level="warning"))
    return found


_JOINTS = 3
"""The most pairs of outputs that one `outputs-both-on` finding names."""


def outputs_both_on(model: Model) -> list[Finding]:
    """Warn about each place that joins two solid-state outputs while some contacts are closed.

    Contacts that can never be closed together, such as the NO and the NC
    contact of one relay, get no warning.
    """
    found = []
    for meet in model.outputs_meet:
        nodes = model.collected.nodes
        on = {c.b for c in meet.rows}
        places = sorted((model.text(n) for n in on & model.collected.terminals), key=name_order)
        pin = joined(places) or model.text(min(on, key=lambda n: nodes[n].key))
        if all(c.kind == "or" for c in meet.rows):
            pin = "This Or"
        join = "join" if len(places) > 1 else "joins"
        texts = []
        for joint in meet.joints[:_JOINTS]:
            closed = joined([side.text for side in joint.contacts])
            one = len(joint.contacts) == 1
            if joint.more:
                closed = f"a contact such as {closed}" if one else f"contacts such as {closed}"
            outputs = joined([side.text for side in joint.outputs])
            texts.append(
                f"{pin} {join} the solid-state outputs {outputs} in parallel while "
                f"{closed} {'is' if one else 'are'} closed."
            )
            if joint.mover is not None:
                texts.append(f"{joint.mover} closes these contacts at the same time.")
            elif not one:
                texts.append("Make sure that these contacts are never closed at the same time.")
        if (more := len(meet.joints) - _JOINTS) > 0:
            texts.append(f"{more} more {'pair meets' if more == 1 else 'pairs meet'} here.")
        frames = sorted({c.where for c in meet.rows}, key=_spot)
        hint = (
            "put two contacts that can't be closed together in series with the outputs, such as the "
            "NO and the NC contact of one relay, or land each output on a place of its own"
        )
        if all(joint.mover for joint in meet.joints):
            hint = "land each output on a place of its own, such as an input or a relay coil"
        problem = " ".join(texts)
        found.append(
            finding("outputs-both-on", *frames, problem=problem, hint=hint, level="warning")
        )
    return found


def _terminals(model: Model, node: int, ends: list[int]) -> list[str]:
    """Return the terminals between *node* and the nearest of *ends*, in order."""
    names = []
    for c in reversed(min((model.path(node, end) for end in ends), key=len)):
        node = c.a + c.b - node
        if node in model.collected.terminals and node not in ends:
            names.append(model.text(node))
    return names


def _reported(a: _Arrival, b: _Arrival) -> bool:
    """Say whether `contact_twice` or `bypassed` reports that *a* and *b* meet."""
    one, two = a.element, b.element
    if one is not None and two is not None and one is not two and _side(one) == _side(two):
        return True
    plain = [x for x in (a, b) if x.element is not None and not x.bridged]
    return (a.bridged or b.bridged) and not plain


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)


def _side(el: Element) -> tuple[int, str | None, bool]:
    """Return the side of a Through part that *el* names."""
    return id(el.device), el.part, el.nc


def mount_location(model: Model) -> list[Finding]:
    """Report each mounted device declared in another location than its hosts.

    A device mounted on hosts in two locations is reported once, with a frame
    at each `.mount()` call that mounts it on a host. A device whose
    mounting is in error has its own finding, so this check skips it. A
    pre-made cable runs from one place to another. So the check skips it,
    and it skips a host that is one.
    """
    found = []
    held = model.collected.fits
    for rec in model.project.devices:
        if rec.premade:
            continue
        hosts = [host for host in rec.hosts if not host.premade] if id(rec) in held else []
        places = list(dict.fromkeys(host.location_name for host in hosts))
        tags = joined([host.called for host in hosts])
        # The pair of each plug of the device, in the order of its faces, as `hosts` is.
        plugs = [
            pair
            for f in rec.attach
            if (pair := rec.faces.get(f)) is not None
            and pair.plug is rec
            and not pair.socket.premade
        ]
        if len(places) > 1:
            found.append(
                finding(
                    "mount-location",
                    *(
                        p.request.site(f"{p.socket.called} is in {p.socket.location_name}")
                        for p in plugs
                    ),
                    problem=f"{rec.called} is mounted on "
                    + joined([f"{host.called} in {host.location_name}" for host in hosts])
                    + ", and it can be in one place only.",
                    hint=f"declare {tags} in the same Location block",
                )
            )
        elif hosts and rec.location is not hosts[0].location:
            which = "which is" if len(hosts) == 1 else "which are"
            found.append(
                finding(
                    "mount-location",
                    plugs[0].request.site(f"mounted on {tags}, {which} in {places[0]}"),
                    hint=f"declare {rec.called} in the same Location block as {tags}",
                )
            )
    return found


def _checked(model: Model, rec: DeviceRec) -> bool:
    """Say whether something uses *rec*, or a `.spare()` names it, so its pins are checked."""
    return id(rec) in model.collected.used or any(
        d.device is rec for d in model.project.spare_decls
    )
