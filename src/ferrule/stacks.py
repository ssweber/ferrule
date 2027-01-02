"""The names that a device has for the parts of the blocks mounted on it.

A block, such as an aux block of a contactor, adds its parts to the device
that it is mounted on. A row names them there: `M1.aux[5]` is a contact of
an aux block on M1, and its pins print the ids M1:53 and M1:54. This module
works out those names and ids. It also lends a device that is declared with
no tag the tag of a device that it is mounted with.

A device, its blocks and the blocks on those blocks are a stack. The device
at the bottom of the stack names the parts of all of them.

`ferrule.mount` decides which faces pair, and this module reads the pairs.
`ferrule.device` calls it to name parts:

- A declaration calls `name_parts()`, before the device has any block.
- Each `.mount()` call calls `name_mounted()`. It names the parts of every
  stack again, from all the calls so far. It also records on each device
  which devices it is mounted with, and which parts each part moves.

The findings `label-clash` and `pin-clash` are made here too. They report
two pins of a stack that would print alike.

`report_untagged()` reports each device that still has no tag once the file
has run.

`ferrule.device` imports this module, so this module imports `Device` for
type checking only. `name_mounted()` gets the devices from its caller.
`name_parts()` and `name_mounted()` write the names into the `DeviceRec` of
each device, and into the `_parts`, `_pins` and `_owners` in which `Device`
looks up a name.
"""

from __future__ import annotations

import ast
import itertools
import json
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import TYPE_CHECKING

from ferrule.contacts import Contacts
from ferrule.findings import Finding, finding, site
from ferrule.hints import Code, Hint
from ferrule.mount import CallKey, Mounting, Pair, _and, pair
from ferrule.parts import Contact, Load, Part, Pin, Through, renamed
from ferrule.project import DeviceRec, RecordedProject, family_of, index_of

if TYPE_CHECKING:
    from ferrule.device import Device

# The blocks on each device, by the id of the device: each pair that mounts a block on
# one of its faces, in the order of the faces.
_Stacks = dict[int, list[Pair]]


def name_mounted(project: RecordedProject, devices: Sequence[Device]) -> Mounting:
    """Pair the faces of every `.mount()` call so far, and name the parts of each stack again.

    Each device that a call names gets its `faces`, `hosts` and `mounted`
    from the pairs (`ferrule.mount.pair`), and its own parts and names
    back. Then each device names the parts of the blocks in its stack
    (`name_parts`). A block that a mistake across calls drops, such as
    one block on two hosts, still names its parts on each host. So does a
    relay with no tag on two modules. Only the build drops such a block or
    relay, so a row that names its parts reads the same before and after the
    mistake. A device higher in a stack comes
    first, so the device at the bottom names the parts last. The
    `label-clash` and `pin-clash` findings of this naming replace those of
    the last one.
    A device with no tag that is mounted with one tagged device takes that
    device's tag (`_lend`), and that device names its parts the same way.
    *devices* are the devices among the things that the calls name. The
    others are strips. Return the pairs and mistakes of every call so far.
    """
    every = list(project._mounted.values())
    for device in every:
        rec = device._rec
        rec.faces, rec.hosts, rec.mounted = {}, [], []
        rec.names, rec.named_on, rec.named_as, rec.shown_on = {}, None, {}, None
        rec.positions = {}
        rec.seats, rec.mates, rec.lender, rec.printed = {}, [], None, {}
        rec.on_screws = frozenset()
    for device in devices:
        rec = device._rec
        if not rec.tagged:
            rec.tag = device.tag = placeholder_tag(type(device))
        defined_parts, defined_pins = device._defined
        if any(part.until_mounted for part in defined_parts.values()):
            rec.parts, rec.pins = dict(defined_parts), dict(defined_pins)
        rec.moves = moved_parts(type(device).moves, rec.parts)
        device._parts, device._pins, device._owners = rec.parts, rec.pins, {}
    mounting = pair(project.mounts)
    for found in mounting.pairs:
        found.socket.faces[found.socket_face] = found
        found.plug.faces[found.plug_face] = found
        for socket_pin, plug_pin in found.pins():
            found.plug.seats[plug_pin] = (found.socket, socket_pin)
        found.plug.on_screws |= found.on_screws()
    for device in every:
        rec = device._rec
        for face, point in rec.attach.items():
            partner = rec.partner(face)
            if partner is not None:
                (rec.hosts if point.plug else rec.mounted).append(partner)
    _lend(devices, mounting.called)
    stacks: _Stacks = {}
    lost = {id(request) for request in mounting.lost}
    for found in sorted(mounting.called, key=_face_index):
        plug = found.plug
        # A relay on two modules has no lender, because each module could lend it a tag.
        shared = id(found.request) in lost and not plug.tagged and plug.lender is None
        if plug.parts_on_host or plug.lender is found.socket or shared:
            stacks.setdefault(id(found.socket), []).append(found)
        elif found.socket.lender is found.plug:
            stacks.setdefault(id(found.plug), []).append(found)
    for device in devices:
        _replace_until_mounted(device, stacks)
    project._clashes = []
    # A device that a mistake drops from mounting has a finding already, so it gets no clash.
    clashed = {id(rec) for rec in mounting.dropped}
    # With wrong numbers=, a pin with no mate can print the label of a pin that has another mate.
    for found in mounting.pairs:
        if (
            found.socket.attach[found.socket_face].misnumbered
            or found.plug.attach[found.plug_face].misnumbered
        ):
            clashed |= {id(found.socket), id(found.plug)}
    heights = {id(d): _height(d._rec, mounting.called, set()) for d in devices}
    order = sorted(devices, key=lambda d: -heights[id(d)])
    for device in order:
        project._clashes += name_parts(device, stacks, clashed)
    named = [found.plug for on in stacks.values() for found in on]
    for block in (rec for rec in named if rec.parts_on_host or rec.lender is None):
        if sum(found.plug is block for found in mounting.called) > 1:
            # No single device shows the block's parts, so findings use the block's own tag.
            block.named_on, block.named_as, block.shown_on, block.printed = None, {}, None, {}
    bottoms = [d._rec for d in order if not heights[id(d)]]
    project._clashes += _pin_clashes(project, bottoms, stacks, clashed)
    return mounting


def _pin_clashes(
    project: RecordedProject, bottoms: Sequence[DeviceRec], stacks: _Stacks, clashed: set[int]
) -> list[Finding]:
    """Return a `pin-clash` finding for each block whose pins print the ids of other screws.

    *bottoms* are the devices at the bottom of their stacks. The wire list
    and the lock name a pin by the tag that it prints under and its name,
    such as M1:13. A block with no tag of its own prints under the tag that
    it borrows. If the host or another block already shows a pin of that
    name there, two screws would share one id. Each
    finding points at the mount of the block that borrows the tag. The
    blocks in *clashed* already have a `label-clash` finding with the same
    fix, so they get no second one. A block that clashes with them still
    gets its own. A strip at the bottom of a stack, such as a ZIPLink
    module, is not a device, so the pins of a cable that borrows its tag
    are not compared with its terminals.
    """
    found: list[Finding] = []
    for rec in bottoms:
        blocks = _blocks(rec, stacks)
        mounts = {id(block): pair for pair, block in blocks}
        # The first pin that prints each id, and the screw under it.
        seen: dict[str, tuple[DeviceRec, tuple[DeviceRec, str]]] = {}
        hits: dict[int, tuple[DeviceRec, dict[str, DeviceRec]]] = {}
        for owner in [rec, *(block for _, block in blocks)]:
            for name in owner.pins:
                key, screw = str(owner.pin_id(name)), owner.screw(name)
                first, under = seen.setdefault(key, (owner, screw))
                same_screw = under[0] is screw[0] and under[1] == screw[1]
                # A block with a tag of its own stands apart under that tag when the host or
                # another block has one of its names (`name_parts`). So a
                # device with a tag of its own never prints the id of another screw.
                if same_screw or (owner.lender is None and first.lender is None):
                    continue
                # The block that borrows its tag is the one that a tag of its own would fix.
                block, other = (first, owner) if owner.lender is None else (owner, first)
                if id(block) in clashed:
                    continue
                hits.setdefault(id(block), (block, {}))[1].setdefault(key, other)
        for block, ids in hits.values():
            others = list(dict.fromkeys(other.called for other in ids.values()))
            each = "both" if len(others) == 1 else "all"
            label = f"{_and([*others, block.called])} {each} print the ids {_and(list(ids))}"
            hint = Hint(
                f"give the {block.type} a tag of its own, such as ", _tagged(project, block)
            )
            found.append(finding("pin-clash", mounts[id(block)].request.site(label), hint=hint))
    return found


def _tagged(project: RecordedProject, rec: DeviceRec) -> Code:
    """Return the declaration of *rec*, which has no tag, with a tag that the drawing does not use."""
    used = {each.tag for each in [*project.devices, *project.strips, *project.cables]}
    tag = next(tag for n in itertools.count(1) if (tag := f"K{n}") not in used)
    if rec.call is None:
        return Code(f'{rec.type}("{tag}", ...)')
    call = ast.parse(rec.call, mode="eval").body
    assert isinstance(call, ast.Call)
    # The tag is the first argument. The device has none, so a tag that the call writes is None.
    given = [*call.args[1:], *(kw for kw in call.keywords if kw.arg != "tag")]
    parts = [ast.get_source_segment(rec.call, part) or "" for part in given]
    name = ast.get_source_segment(rec.call, call.func)
    return Code(f"{name}({', '.join([json.dumps(tag), *parts])})")


def _replace_until_mounted(device: Device, stacks: _Stacks) -> None:
    """Drop each part of *device* that `until_mounted` marks, when a block joins its family.

    A block joins the family when it sets `parts_on_host` and has a part of
    that family. The pins of a dropped part go too, unless another part has
    them. So `EStop("ES1").mount(ECX1030())` has only the block's contact,
    and the block takes position 1.
    """
    rec = device._rec
    families = {
        family_of(key)
        for _, block in _blocks(rec, stacks)
        if block.parts_on_host
        for key in block.parts
    }
    dropped = {
        key for key, part in rec.parts.items() if part.until_mounted and family_of(key) in families
    }
    if not dropped:
        return
    kept = {
        name for key, part in rec.parts.items() if key not in dropped for name in part.pin_names
    }
    gone = {name for key in dropped for name in rec.parts[key].pin_names} - kept
    rec.parts = {key: part for key, part in rec.parts.items() if key not in dropped}
    rec.pins = {name: pin for name, pin in rec.pins.items() if name not in gone}
    rec.moves = {
        mover: tuple(part for part in moved if part in rec.parts)
        for mover, moved in rec.moves.items()
        if mover in rec.parts
    }
    device._parts, device._pins = rec.parts, rec.pins


def _lend(devices: Sequence[Device], pairs: Sequence[Pair]) -> None:
    """Give each device with no tag the tag of the one device that can lend it one.

    The devices that can lend a tag to a device with no tag are the devices
    that *pairs* mount it with and that have a tag of their own (`_givers`).
    When none of them has one, the devices that took a tag can lend it. So
    a suppressor in the socket of CR1 takes CR1 from the socket, which
    takes it from the relay. The device that lends the tag becomes the
    `lender`. A device that no device, or more than one, can lend a tag to
    keeps its placeholder tag and no lender. `report_untagged` reports it
    once the file has run.

    Each round decides from the lenders of the round before, so the order
    of the declarations changes no lender.
    """
    waiting = []
    for device in devices:
        rec = device._rec
        if rec.tagged:
            continue
        waiting.append(device)
        for found in pairs:
            mate = (
                found.socket if found.plug is rec else found.plug if found.socket is rec else None
            )
            if mate is not None and not any(mate is other for other in rec.mates):
                rec.mates.append(mate)
    while lent := [
        (device, givers[0])
        for device in waiting
        if len(givers := _givers(device._rec)) == 1 and device._rec.lender is None
    ]:
        for device, lender in lent:
            device._rec.lender = lender
            device._rec.tag = device.tag = lender.tag


def _givers(rec: DeviceRec) -> list[DeviceRec]:
    """Return the devices that can lend *rec* a tag: its mates with a tag of their own.

    When no mate has a tag of its own, return the mates that took one. A
    pre-made cable between two tagged mates takes the tag of the one that
    its plug goes into, as a ZIPLink cable takes its module's.
    """
    tagged = [mate for mate in rec.mates if mate.tagged]
    if rec.premade and len(tagged) > 1:
        hosts = [mate for mate in tagged if any(mate is host for host in rec.hosts)]
        tagged = hosts if len(hosts) == 1 else tagged
    return tagged or [mate for mate in rec.mates if mate.lender is not None]


def placeholder_tag(cls: type) -> str:
    """Return the tag that a device of *cls* declared with no tag shows until it takes one."""
    return f"<{cls.__name__}>"


def report_untagged(project: RecordedProject) -> None:
    """Report `untagged` for each device with no tag that takes no tag from a device mounted with it.

    The project calls it once the file has run, when every `.mount()` call
    is known. When a mistake drops a device from mounting, such as a
    `mount-misfit` or a `mount-twice` error, that error is its only finding.
    The other device of a misfit gets no `untagged` either, because no mount
    could give it a tag.
    """
    called = {id(request.device) for request in project.mounts}
    # A device that a left-out statement names, such as a `.mount()`, may be mounted there.
    called |= {id(rec) for rec in project.left_out.devices}
    mounting = pair(project.mounts)
    dropped = {id(rec) for rec in mounting.dropped} | mounting.misfits
    for rec in project.devices:
        if rec.tagged or rec.lender is not None or id(rec) in dropped:
            continue
        if not rec.mates and id(rec) in called:
            continue
        example = _tagged(project, rec)
        givers = _givers(rec)
        if not rec.mates:
            problem = "it is mounted with no device, so nothing gives it a tag"
            hint = Hint(
                "give it a tag, such as ", example, ", or mount it on the device that holds it"
            )
        elif len(givers) > 1:
            tags = _and([giver.tag for giver in givers])
            problem = f"it is mounted with {tags}, so it could take the tag of any of them"
            hint = Hint("give it a tag of its own, such as ", example)
        else:
            problem = "no device that it is mounted with has a tag"
            hint = Hint("give one of them a tag, such as ", example)
        project.report(
            "untagged",
            site(rec.where, f"{rec.type}() has no tag", rec.type),
            problem=problem,
            hint=hint,
        )


def _face_index(found: Pair) -> tuple[int, tuple[CallKey, int]]:
    """Return where the socket of *found* is among the faces of its device, then `Pair.order`."""
    return list(found.socket.attach).index(found.socket_face), found.order


def _height(rec: DeviceRec, pairs: Sequence[Pair], seen: set[int]) -> int:
    """Return the number of blocks below *rec* in its stack: 0 for a device that is no block.

    A device that takes the tag of its lender counts as a block on the lender.
    """
    if id(rec) in seen:
        return 0
    if rec.lender is not None:
        below = [rec.lender]
    elif rec.parts_on_host:
        below = [found.socket for found in pairs if found.plug is rec]
    else:
        return 0
    if not below:
        return 0
    return 1 + max(_height(other, pairs, seen | {id(rec)}) for other in below)


def _block(found: Pair, host: DeviceRec) -> DeviceRec:
    """Return the device of *found* that is a block on *host*: the one that is not *host*."""
    return found.socket if found.plug is host else found.plug


def _blocks(
    rec: DeviceRec, stacks: _Stacks, seen: frozenset[int] = frozenset()
) -> list[tuple[Pair, DeviceRec]]:
    """Return the pairs of the blocks on *rec* and on its blocks, depth first, in face order.

    Each pair comes with its block. A block is a device whose type sets
    `parts_on_host`, or a device that takes the tag of the device that it
    is mounted with. A block of a block may be its plug, such as a
    suppressor module, or its socket, such as the cordset at the end of an
    extension.
    """
    out: list[tuple[Pair, DeviceRec]] = []
    for found in stacks.get(id(rec), []):
        block = _block(found, rec)
        if id(block) not in seen and not any(block is other for _, other in out):
            out += [(found, block), *_blocks(block, stacks, seen | {id(rec)})]
    return out


def name_parts(host: Device, stacks: _Stacks, clashed: set[int]) -> list[Finding]:
    """Give *host* a name for each part of the blocks in its stack, and return the clashes.

    A device with no blocks keeps the names of its type, unless one of its
    contacts has the bare name of a family with other contacts (`_grown`).

    The blocks keep their parts and pins. *host* only gains names for them.
    A block keeps the names of its own stack too. So a row that names a part
    on the block means the same part whether it comes before or after the
    `.mount()` call, and the build reports it in both cases.

    A part joins the host's family of the same name. A family with one
    member keeps the plain name, unless the host's type declares the family
    with `Each`: such a family is always indexed, as its own parts are, so
    `ES1.contact[1]` names the first contact whether a block brings it or
    not. A family with more is indexed: the host's
    own parts come first, then each block's parts, in the order of
    `_blocks`. `_places` decides the position of each part, `_family_keys`
    names the part by it, and `_positioned` prints it in front of the
    numbers of a positioned block, such as 23. A pin is shown under the
    host's tag with the name that the block's type gives it, or with the
    name that it prints there. If a pin of the block
    prints the same label as a pin already shown there, a `label-clash`
    finding reports it, and the block's pins are shown under its own tag.
    The block is added to *clashed*, and `_pin_clashes` then gives it no
    second finding.
    A block with a tag of its own prints its pins under that tag when a
    block in the stack that borrows a tag, before or after it, has one of
    its names. A block that borrows the tag of the block being named does
    not count. If such a block prints one of its labels, the `label-clash`
    finding names the block with the tag of its own. So the face order
    does not change which block prints under its own tag.
    A pin that sits in a socket prints as the socket pin under it
    (`DeviceRec.pin_id`), so the host shows only the block's other pins.
    The parts that a block's own `moves` lists move each other under their
    names on the host too.
    """
    rec = host._rec
    blocks = _blocks(rec, stacks)
    found: list[Finding] = []
    entries: list[tuple[str, Part, DeviceRec]] = [
        (key, part, rec) for key, part in rec.parts.items()
    ]
    if not blocks and not _grown(entries, rec):
        _move_timed(rec)
        return found
    pins = dict(rec.pins)
    owners: dict[str, tuple[DeviceRec, str]] = {name: (rec, name) for name in rec.pins}
    # A pin of the host that sits in a block's socket prints as the block's pin under it.
    printed = {pin.text: rec.called for name, pin in rec.pins.items() if name not in rec.seats}
    # Renaming a part keeps its key and its place, so the loop below keeps these places.
    listed = entries + [(key, part, brec) for _, brec in blocks for key, part in brec.parts.items()]
    places = _places(listed, rec)
    # The pins that each block shows on the host, and the name and label that each prints.
    shows: dict[int, tuple[dict[str, Pin], dict[str, str]]] = {}
    for _, brec in blocks:
        shown = {name: pin for name, pin in brec.pins.items() if name not in brec.seats}
        placed = zip(listed, places, strict=True)
        brec.printed = _positioned(brec, {k: at for (k, _, owner), at in placed if owner is brec})
        shows[id(brec)] = shown, {n: brec.printed.get(n, pin.text) for n, pin in shown.items()}
    borrowed = dict(printed)
    named: list[DeviceRec] = []
    for mounted, brec in blocks:
        named.append(brec)
        shown, texts = shows[id(brec)]
        own = brec.tagged and brec.lender is None
        seen = borrowed
        lent_names: set[str] = set()
        if own:
            # A block with a tag of its own is the one set apart, whatever the face order.
            # So it is compared with the names and labels of every block
            # that borrows a tag, before or after it, except a block that borrows its tag.
            # A block that borrows a tag is not compared with the labels of a block with a
            # tag of its own.
            lent = [b for _, b in blocks if b.lender is not None and not _borrows(b, brec)]
            lent_names = {b.printed.get(name, name) for b in lent for name in shows[id(b)][0]}
            seen = {text: b.called for b in reversed(lent) for text in shows[id(b)][1].values()}
            seen |= printed
        clashes = {text: seen[text] for text in texts.values() if text in seen}
        if clashes and id(brec) not in clashed:
            others = list(dict.fromkeys(clashes.values()))
            each = "both" if len(others) == 1 else "all"
            own_numbers = [
                block
                for block in [rec, *named]
                if _states_numbers(block)
                and clashes.keys() & {pin.text for pin in block.pins.values()}
            ]
            clashed.add(id(brec))
            found.append(
                finding(
                    "label-clash",
                    mounted.request.site(
                        f"{_and([*others, brec.called])} {each} print {_and(list(clashes))}"
                    ),
                    hint=_clash_hint(brec, others, own_numbers),
                )
            )
        taken = pins.keys() | lent_names
        apart = bool(clashes) or any(brec.printed.get(name, name) in taken for name in shown)
        names: dict[str, str] = {}
        for name, pin in shown.items():
            as_printed = brec.printed.get(name, name)
            key = f"{brec.tag}:{as_printed}" if apart else as_printed
            pins[key] = pin._copy(name=key, label=texts[name]) if key != name else pin
            owners[key] = (brec, name)
            printed.setdefault(texts[name], brec.called)
            if not own:
                borrowed.setdefault(texts[name], brec.called)
            names[name] = key
        # A pin in a socket of the host is the screw under it. So a `.pin()` on the host that
        # names the block's part lands on the screws, and the screw takes the pin's function:
        # `R5_8.pin(Return, N)` reaches the coil returns of its relays.
        screws: dict[str, Pin] = {}
        for name, (socket, screw) in brec.seats.items():
            if socket is rec:
                function = brec.pins[name].function
                if pins[screw].function is None and function is not None:
                    pins[screw] = pins[screw]._copy(function=function)
                screws[name] = pins[screw]
        for key, part in brec.parts.items():
            part = renamed(part, names, texts) if apart or brec.printed else part
            entries.append((key, _on_screws(part, screws) if screws else part, brec))
        brec.named_on = rec
        brec.named_as = {}
        brec.shown_on = None if apart else rec
    parts: dict[str, Part] = {}
    rec.names = {}
    indexed = {name for name, each in type(host)._families.items() if each.indexed}
    keys = _family_keys(entries, places, rec, indexed)
    rec.positions = dict(zip(keys, places, strict=True))
    for (key, part, owner), new in zip(entries, keys, strict=True):
        parts[new] = part
        rec.names[new] = (owner, key)
        if owner is not rec:
            owner.named_as[key] = new
    # A block's part that joins a family of the host is moved by the part that
    # moves that family: a contactor's coil moves the aux contact of its aux block.
    own_moves = moved_parts(type(host).moves, rec.parts)
    rec.moves = {
        mover: (
            *(rec.built_name(part) for part in own_moves[mover]),
            *(
                new
                for new, (owner, _) in rec.names.items()
                if owner is not rec and owner.named_on is rec and family_of(new) in moved
            ),
        )
        for mover, moved in type(host).moves.items()
    }
    # A relay in a socket of a base moves its own contact: coil[2] moves ch[2] on R5-8.
    for brec in named:
        for mover, moved in brec.moves.items():
            if mover in brec.named_as and brec.named_on is rec:
                rec.moves[brec.named_as[mover]] = tuple(
                    brec.named_as[part] for part in moved if part in brec.named_as
                )
    _move_timed(rec)
    host._parts = parts
    host._pins = pins
    host._owners = owners
    return found


def moved_parts(
    moves: Mapping[str, tuple[str, ...]], parts: Mapping[str, Part]
) -> dict[str, tuple[str, ...]]:
    """Return *moves* with the parts in *parts* that each moved name means.

    A moved name is a part, or a family such as `aux`, which means each part
    of it that *moves* does not list by its own name. A name that the device
    does not have is left out.
    """
    listed = {name for moved in moves.values() for name in moved}
    return {
        mover: tuple(
            part
            for name in moved
            for part in parts
            if part == name or (family_of(part) == name and part not in listed)
        )
        for mover, moved in moves.items()
    }


def _move_timed(rec: DeviceRec) -> None:
    """Add to `rec.moves` each timed contact that the `moves` of its type leaves out.

    The coil of the device moves it, so the coil of any contactor moves the
    contacts of a timer block. On a type with no `moves`, the coil moves
    every contact, because the checks count them all as moved.
    """
    named = rec.names or {name: (rec, name) for name in rec.parts}
    contacts = {
        rec.built_name(key) if owner is rec else name: owner.parts[key]
        for name, (owner, key) in named.items()
        if isinstance(owner.parts[key], Through)
    }
    moved = {name for names in rec.moves.values() for name in names}
    late = [name for name, part in contacts.items() if part.delay and name not in moved]
    coils = [name for name, part in rec.parts.items() if isinstance(part, Load) and part.default]
    if late and coils:
        more = late if rec.moves else contacts
        rec.moves[coils[0]] = (*rec.moves.get(coils[0], ()), *more)


def _states_numbers(block: DeviceRec) -> bool:
    """Return whether *block* is a contact block whose dict gives the numbers that it prints."""
    contacts = [part for part in block.parts.values() if isinstance(part, Contact)]
    return block.positioned and any(part.digits == {} for part in contacts)


def _clash_hint(brec: DeviceRec, others: Sequence[str], own_numbers: Sequence[DeviceRec]) -> str:
    """Return the hint for a block *brec* that prints a label of each of *others*.

    *own_numbers* lists the contact blocks of the clash whose dict gives the
    numbers that the block itself prints. A text leaves the first digit to
    the host, and then no two of them print one number. The hint names no
    tag, because the devices print the same labels under any tag.
    """
    block = own_numbers[-1] if own_numbers else brec
    option, contacts = next(
        ((name, value) for name, value in block.options.items() if isinstance(value, Contacts)),
        ("", None),
    )
    if own_numbers:
        return (
            f'write {option}="{contacts}" for the {block.type}, so that its place on the host '
            "gives the first digit of each number"
        )
    labels = _and([other + "'s" for other in others])
    ways = [f"choose a part for {brec.called} whose labels differ from {labels}"]
    ways.append("mount it on another host")
    if contacts is not None:
        example = '{"83..84": "NO"}'
        ways.append(f"write the numbers that its maker prints in {option}=, such as {example}")
    return f"{', '.join(ways[:-1])}, or {ways[-1]}"


def _borrows(rec: DeviceRec, lender: DeviceRec) -> bool:
    """Return whether *rec* takes its tag from *lender*, directly or through other borrowers."""
    seen: set[int] = set()
    at = rec.lender
    while at is not None and id(at) not in seen:
        if at is lender:
            return True
        seen.add(id(at))
        at = at.lender
    return False


def _positioned(brec: DeviceRec, places: Mapping[str, int]) -> dict[str, str]:
    """Return the name that each contact pin of a positioned block prints on its host.

    *places* maps each part of the block to its position there. Each pin
    prints the position of its contact, then its function digit: pin 3 of
    the second contact prints 23, as EN 50005 marks it. A pin whose contact
    states no digit for it prints its own label, so the map leaves it out.
    The map is empty for a block that is not positioned.
    """
    if not brec.positioned:
        return {}
    out: dict[str, str] = {}
    for key, part in brec.parts.items():
        if isinstance(part, Contact):
            digits = part.digits if part.digits is not None else {n: n for n in part.pin_names}
            out |= {n: f"{places[key]}{d}" for n, d in digits.items() if n not in brec.seats}
    return out


def _on_screws(part: Part, screws: Mapping[str, Pin]) -> Part:
    """Return a copy of *part* whose pins that *screws* holds are the screws under them."""
    return part.with_pins(lambda pin: screws.get(pin.name, pin))


def _places(entries: Sequence[tuple[str, Part, DeviceRec]], host: DeviceRec) -> list[int]:
    """Return the position of each part in *entries* in its family on *host*, in the same order.

    A contact that states its position has it on the host too
    (`Contact.position`). So a contact that you add to a contactor never
    moves the contacts of its front block, and the two can have one
    position. An indexed part of the host has its index. A part of the host
    with the bare name, such as `contact` beside `contact[2]`, has the first
    position that no other part of the host has. Every other part, such as
    the contact of a contact block, has the next position after the host's
    own parts and the parts before it.
    """
    last: dict[str, int] = {}
    taken: dict[str, set[int]] = {}
    for key, part, owner in entries:
        if owner is host:
            family = family_of(key)
            last[family] = max(last.get(family, 0), index_of(key))
            stated = part.position if isinstance(part, Contact) else None
            taken.setdefault(family, set()).add(index_of(key) if stated is None else stated)
    out: list[int] = []
    for key, part, owner in entries:
        family = family_of(key)
        place = part.position if isinstance(part, Contact) else None
        if place is None and owner is host:
            free = next(i for i in itertools.count(1) if i not in taken[family])
            place = index_of(key) if "[" in key else free
        elif place is None:
            place = last.get(family, 0) + 1
        last[family] = max(last.get(family, 0), place)
        out.append(place)
    return out


def _grown(entries: Sequence[tuple[str, Part, DeviceRec]], host: DeviceRec) -> set[str]:
    """Return the families of *host* whose parts are named by their positions.

    One kind is a family that a block adds to. The other is a family where
    a contact of *host* has the bare name `aux` beside other contacts, such
    as the contacts `aux` and `aux[2]`. `C1.aux` means the only contact that
    fits, so it can't be the name of one of them.
    """
    contacts = Counter(family_of(key) for key, part, _ in entries if isinstance(part, Contact))
    return {
        family_of(key)
        for key, part, owner in entries
        if owner is not host or (isinstance(part, Contact) and contacts[key] > 1)
    }


def _family_keys(
    entries: Sequence[tuple[str, Part, DeviceRec]],
    places: Sequence[int],
    host: DeviceRec,
    indexed: Collection[str],
) -> list[str]:
    """Return the name that each part in *entries* has on *host*, in the same order.

    *places* are the positions of the parts (`_places`). A family that is
    not in `_grown` keeps its names. In a family that is, a lone part has
    the plain name, unless the family is in *indexed*. Otherwise the index
    of a part is its position. When several contacts have the same
    position, the index of each is its printed numbers, such as
    `aux[53..54]`. When they print the same numbers too, which is a
    `label-clash`, the index of each is the position and a count, such as
    `aux[5, 2]`.
    """
    families = [family_of(key) for key, _, _ in entries]
    grown = _grown(entries, host)
    count = Counter(families)
    sharing = Counter(zip(families, places, strict=True))
    spans = [_span(part) for _, part, _ in entries]
    printing = Counter(zip(families, spans, strict=True))
    nth: Counter[tuple[str, int]] = Counter()
    out: list[str] = []
    for (key, _, owner), family, place, span in zip(entries, families, places, spans, strict=True):
        if family not in grown or (owner is host and "[" in key and not place):
            out.append(key)
        elif count[family] == 1 and family not in indexed:
            out.append(family)
        elif sharing[family, place] == 1:
            out.append(f"{family}[{place}]")
        elif span and printing[family, span] == 1:
            out.append(f"{family}[{span}]")
        else:
            nth[family, place] += 1
            out.append(f"{family}[{place}, {nth[family, place]}]")
    return out


def _span(part: Part) -> str:
    """Return the printed numbers of a contact, such as "53..54", or "" for any other part.

    They are the numbers of its NO side, or of its NC side when it has no other.
    """
    if not isinstance(part, Contact):
        return ""
    return ", ".join(f"{a.text}..{b.text}" for a, b in part.poles or part.nc)
