"""Checks on what a part of a device switches: a coil or an overload's poles whose contacts are never used."""

from __future__ import annotations

from ferrule.checks._common import joined
from ferrule.checks.devices import open_guards
from ferrule.findings import Finding, finding, site
from ferrule.hints import Code, Hint, spread
from ferrule.model import Model
from ferrule.parts import Load, Part, Through, is_contact_set
from ferrule.project import DeviceRec, py_name

# A part of a device: the device's record, and the name of the part on it.
_At = tuple[DeviceRec, str]


def contacts_unused(model: Model) -> list[Finding]:
    """Report each device with a wired part that moves contacts, when nothing uses any of them.

    The type's `moves` says which part moves which, such as a relay's coil
    or the poles of an overload. On a type that sets no `moves`, each Load
    part counts as moving every Through and Contact part. Such a type with
    no contact set (`is_contact_set`), such as a PLC or a sensor, has no
    finding here, because `unconnected-pin` reports its outputs. A part is
    wired when a row names it, or when wires reach every pin of it, such as
    from `.pin()`.

    A moved part counts as used when a row names it, by any name, or when
    a wire, a `.pin()` or a `.spare()` is on one of its pins. A pin that it
    shares with the part that moves it does not count. A `.pin()` on that
    pin may be meant for the coil, such as `.pin(Return, DC_0V)` on a coil
    common. A moved part also counts as used when another finding already
    reports it, such as `guard-not-in-series`, or reports one of its pins.
    The drawing then gets one finding for that mistake. One used contact is
    enough for the part that moves it.

    A device and the blocks mounted on it are checked as one, by the names
    that rows use for their parts: `M1.aux[2]` in a row is a used contact
    of M1. A block is checked with the device at the bottom of its stack.
    """
    col = model.collected
    rows = [*col.uses, *col.starts, *col.endpoints]
    named = {(id(el.device), el.part) for el in rows if el.part}
    reported = open_guards(model)
    landed = {col.pin(decl.device, name) for decl in model.project.pin_decls for name in decl.pins}
    tied = ("mount", "join", "jumper")
    wires = {n for c in model.connections if c.kind not in tied for n in (c.a, c.b)} | col.ports
    covered = landed | wires | set(model.spared) | model.unresolved
    found: list[Finding] = []
    for rec in model.project.devices:
        if rec.named_on is not None:
            continue
        parts: dict[str, _At] = rec.names or {name: (rec, name) for name in rec.parts}
        idle: list[tuple[str, tuple[str, ...]]] = []
        for movers, moved in _moves(rec, parts):
            live = [name for name in movers if _wired(model, parts[name], named, wires)]
            own = {
                (id(parts[name][0]), pin) for name in movers for pin in _part(parts[name]).pin_names
            }
            used = any(_used(model, parts[name], named | reported, covered, own) for name in moved)
            if moved and not used:
                idle += [(name, moved) for name in live]
        if idle:
            in_rows = all((id(parts[name][0]), parts[name][1]) in named for name, _ in idle)
            found.append(_unused(rec, parts, idle, in_rows))
    return found


def _moves(rec: DeviceRec, parts: dict[str, _At]) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """Return the parts of *rec* that move others, each with the parts that it moves, by the names that rows use.

    *parts* maps each of those names to its part. `DeviceRec.moves` names a
    part of *rec* itself by its name in the built project, and a part of a
    mounted block by the name that rows use.
    """

    def called(listed: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(
            name
            for name, (owner, key) in parts.items()
            if (rec.built_name(key) if owner is rec else name) in listed
        )

    if rec.moves:
        return [(called((mover,)), called(moved)) for mover, moved in rec.moves.items()]
    roles = {name: _part(at) for name, at in parts.items()}
    loads = tuple(name for name, part in roles.items() if isinstance(part, Load))
    moved = tuple(name for name, part in roles.items() if isinstance(part, Through))
    if not any(is_contact_set(roles[name]) for name in moved):
        return []
    return [(loads, moved)]


def _part(at: _At) -> Part:
    return at[0].parts[at[1]]


def _wired(model: Model, at: _At, named: set[tuple[int, str]], wires: set[int]) -> bool:
    """Say whether a row names the part *at*, or wires reach every pin of it.

    `.spare()` on a pin, or a finding that nothing reaches the pin, says
    that no wire does.
    """
    owner, key = at
    if (id(owner), key) in named:
        return True
    pin = model.collected.pin
    pins = [{pin(owner, name), pin(*owner.screw(name))} for name in _part(at).pin_names]
    reached = all(each <= model.connected and not each & model.spared.keys() for each in pins)
    return reached and any(each & wires for each in pins)


def _used(
    model: Model,
    at: _At,
    named: set[tuple[int, str]],
    covered: set[int],
    own: set[tuple[int, str]],
) -> bool:
    """Say whether a row names the moved part *at*, or a declaration or a wire is on one of its pins.

    *own* holds the pins of the part that moves it.
    """
    owner, key = at
    if (id(owner), key) in named:
        return True
    pins = [pin for pin in _part(at).pin_names if (id(owner), pin) not in own]
    # A declaration on the screw under a relay's pin covers the pin too.
    return any(
        model.collected.pin(owner, pin) in covered
        or model.collected.pin(*owner.screw(pin)) in covered
        for pin in pins
    )


def _unused(
    rec: DeviceRec,
    parts: dict[str, _At],
    idle: list[tuple[str, tuple[str, ...]]],
    in_rows: bool,
) -> Finding:
    """Return the finding for *rec*, with its parts by the names that rows use.

    *idle* lists each part that moves contacts, and the contacts. *in_rows*
    says whether rows name each of those parts. A contact with `guards=`
    stops what it guards when the device trips. When a part that is no Load
    moves it, the finding says that a trip would stop nothing.
    """
    device = py_name(rec.tag)

    def text(name: str) -> str:
        relay = rec.relay_at(name)
        return f"{device}.{name}" if relay is None else relay.text + relay.spot(name)

    movers = [text(name) for name, _ in idle]
    moved = list(dict.fromkeys(name for _, names in idle for name in names))
    texts = [text(name) for name in moved]
    keys = ", ".join(f'"{name}"' for name in moved)
    one, only = len(movers) == 1, len(moved) == 1
    if in_rows:
        state = "is in a row" if one else "are in rows"
        none = "is in none" if only else "are in none"
    else:
        state = "is wired" if one else "are wired"
        none = "is in no row" if only else "are in no row"
    label = f"{joined(movers)} {state}, and {joined(texts)} {none}"
    if any(
        _guards(parts[name]) for mover, names in idle for name in names if not _load(parts[mover])
    ):
        label += f". A trip of {device} would stop nothing"
    relay = rec.relay_at(moved[0])
    contact = Code(rec.code, f".{moved[0]}") if relay is None else rec.part_code(moved[0])
    sides = [side.code for side in rec.contacts_in(None) if side.name == moved[0]]
    use = spread(sides, last=" or ") if sides else contact
    use = use if only else "one of them"
    stays = "it stays" if only else "they stay"
    spare = Code(rec.code, f".spare({keys})")
    hint = Hint("use ", use, " in a row, or declare ", spare, f" if {stays} unwired")
    return finding("contacts-unused", site(rec.where, label), hint=hint, level="warning")


def _load(at: _At) -> bool:
    return isinstance(_part(at), Load)


def _guards(at: _At) -> bool:
    return _part(at).guards is not None
