"""The check on the channels of a safety relay.

A safety relay reads an e-stop twice, through two channels. The type of the
relay states the inputs that each channel needs, and the test output that feeds
each input (`Device.channels`). The check warns about two mistakes:

- `one-channel`: a device breaks one channel, and no contact of it is on the way
  to an input of the other channel. A device breaks a channel when one of the
  channel's inputs has no source once the contacts of the device are open.
- `wrong-test-output`: a test output feeds an input that has another test output
  of its own.

The way to an input runs back from the input through every pole, also through
fuses and terminals, and ends at the first rail or source pin that it meets.
A branch that leads to no source, such as the reset circuit after an input, is
not on the way. An input with no source, such as a spare one, is left out.

These circuits get no warning:

- An input that a plain 24 V rail feeds. A light curtain is wired that way.
- One contact that feeds S12 and S52 of an MSR127TP, with S21 joined to S22. It
  breaks both channels. Rockwell prints this circuit on page 5-27 of its catalog
  S117-CA001A-EN-P.
- Two devices that each break one channel, because they can be the two switches
  of one gate. Page 20 of Dold's LG 5925 manual wires a gate that way:
  https://cdn.automationdirect.com/static/manuals/safetyrelays/lg5925_lh5925.pdf
  The build doesn't know where a switch is mounted. So two switches in one
  channel and one in the other get no warning either. Two e-stops are never one
  e-stop, so a device whose type sets `estop` gets the warning in any case.

When one contact of an e-stop is in a channel, and another drives a relay whose
contact is in the other channel, the e-stop and the relay each get a warning.

No message says that a circuit without a warning is right.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence, Set
from dataclasses import dataclass
from itertools import permutations

from ferrule.checks._common import contact_use, contacts_like, joined, what_at
from ferrule.circuit import Circuit, Pole, PoleKey
from ferrule.findings import Finding, Where, finding
from ferrule.grammar import elements
from ferrule.hints import Code, Hint
from ferrule.model import Model
from ferrule.parts import Contact
from ferrule.positions import Turn
from ferrule.project import DeviceRec


@dataclass(frozen=True, eq=False)
class _Input:
    """An input of a channel that something feeds.

    `name` and `output` are the names of two parts of the relay: the input, and
    the test output that the type states for it. `point` is the point of the
    input, and `sources` are the points that feed it. `contacts` maps each
    device to the poles of its contacts on the way from them.
    """

    name: str
    output: str
    point: int
    sources: Set[int]
    contacts: dict[DeviceRec, set[PoleKey]]


def channels(model: Model) -> list[Finding]:
    """Compare the channels of each device whose type states them."""
    relays = [rec for rec in model.project.devices if rec.channels]
    if not relays:
        return []
    circuit = Circuit.of(model)
    found: list[Finding] = []
    for rec in relays:
        fed = [_fed(model, circuit, rec, channel) for channel in rec.channels]
        for one, other in permutations(filter(None, fed), 2):
            found += _one_channel(model, circuit, rec, one, other)
        for channel in fed:
            for each in channel:
                found += _wrong_output(model, rec, each)
    return found


def _one_channel(
    model: Model, circuit: Circuit, rec: DeviceRec, one: Sequence[_Input], other: Sequence[_Input]
) -> list[Finding]:
    """Warn about each device that breaks the channel *one* and has no contact in *other*."""
    here = dict.fromkeys(device for each in one for device in each.contacts)
    there = dict.fromkeys(device for each in other for device in each.contacts)
    # A device that breaks only *other* can be the second switch of a gate.
    second = any(
        device not in here and not device.estop and _broken(circuit, other, device)
        for device in there
    )
    found = []
    for device in here:
        broken = _broken(circuit, one, device)
        if device in there or broken is None or (second and not device.estop):
            continue
        # The second contact goes to an input with another test output than the broken one, or
        # on plain 24 V to an input on the same rail.
        tested = _point(model, rec, broken.output) in broken.sources
        to = max(other, key=lambda each: (each.sources != broken.sources) == tested)
        rest = joined([_pin(rec, each.name) for each in other])
        order = {id(r): i for i, r in enumerate(model.project.devices)}
        poles = sorted(broken.contacts[device], key=lambda x: (order[id(x.rec)], *x[1:]))
        # A relay that has a name on its module goes by that name.
        relays = [pole.rec.relay_of(pole.name) for pole in poles]
        names = dict.fromkeys(device.tag if relay is None else relay.name for relay in relays)
        found.append(
            finding(
                "one-channel",
                _at(model, {_contact(pole) for pole in poles}),
                _at(model, {(rec, to.name, False)}),
                problem=f"{_pin(rec, broken.name)} is fed through a contact of {joined(list(names))}, "
                f"and {rest} {'is' if len(other) == 1 else 'are'} not.",
                hint=_second_contact(model, circuit, one, device, rec.part_code(to.name)),
                level="warning",
            )
        )
    return found


def _broken(circuit: Circuit, channel: Sequence[_Input], device: DeviceRec) -> _Input | None:
    """Return the first input of *channel* that nothing feeds once *device* opens its contacts."""
    for each in channel:
        poles = each.contacts.get(device)
        if poles and not circuit.powered({each.point}, poles):
            return each
    return None


def _second_contact(
    model: Model, circuit: Circuit, one: Sequence[_Input], device: DeviceRec, end: Code
) -> Hint:
    """Return the hint that puts a contact of *device*, which breaks *one*, in series with *end*."""
    ways = [(each, poles) for each in one if (poles := each.contacts.get(device))]
    kinds = {(_turn(pole), pole.nc) for _, poles in ways for pole in poles}
    move = None
    broken = {_contact(pole) for _, poles in ways for pole in poles}
    for side in contacts_like(device, broken):
        if side.delay is not None:
            continue
        match contact_use(model, side):
            case "free":
                return Hint("put ", side.code, " in series with ", end)
            case "spare":
                take = Hint("take ", side.code, " out of .spare(), and put it in series with ")
                return Hint(take, end)
    for side in device.contacts_in(None):
        this = side.owner, side.part, side.nc
        if side.delay is not None or this not in broken:
            continue
        # The device has to break its first channel also without the contact that moves.
        rest = [(each, {pole for pole in poles if _contact(pole) != this}) for each, poles in ways]
        if any(not circuit.powered({each.point}, poles) for each, poles in rest):
            move = side.code
    if move is not None:
        return Hint("move ", move, ", so that it is in series with ", end)
    kind = "NC" if any(nc for _, nc in kinds) else "NO"
    turns = [turn for turn, _ in kinds if turn is not None]
    turned = min(turns, key=lambda turn: turn.closes, default=None)
    if turned is None:
        kind_text = f"{kind} contact"
    else:
        kind_text = f"contact that closes in {' or '.join(turned.closing)}"
    article = "an" if kind == "NC" else "a"
    # A type can declare its contacts one by one, and then the build can't tell which open together.
    alone = not device.contacts and turned is None
    free = alone and any(
        side.nc == (kind == "NC") and side.delay is None and contact_use(model, side) == "free"
        for side in device.contacts_in(None)
    )
    if free:
        first = Hint("use a free contact of ", device.code, " that opens with it")
    else:
        first = Hint(f"add {article} {kind_text} to ", device.code)
    # The build doesn't know whether the device takes another contact, so the hint gives both ways.
    # The contact of a second device would not open when somebody pushes this e-stop, so the other
    # way is one device with two contacts.
    if device.estop:
        other = "an e-stop"
    elif device.contactor:
        other = "a contactor"
    elif turned is not None:
        other = "a selector switch"
    else:
        other = "a relay" if device.coils else "a device"
    return Hint(
        first,
        f", or use {other} with a second {kind_text}, and put that contact in series with ",
        end,
    )


def _contact(pole: PoleKey) -> tuple[DeviceRec, str, bool]:
    """Return the contact of *pole*: its device, its part, and whether it is the NC side."""
    return pole.rec, pole.name, pole.nc


def _turn(pole: PoleKey) -> Turn | None:
    """Return the positions of the selector switch that close *pole*, or None for any other contact."""
    return pole.part.turn if isinstance(pole.part, Contact) else None


def _wrong_output(model: Model, rec: DeviceRec, each: _Input) -> list[Finding]:
    """Warn about each test output that feeds the input *each* and is not its own."""
    own, name = _point(model, rec, each.output), _pin(rec, each.name)
    end, start = rec.part_code(each.name), rec.part_code(each.output)
    if _node(model, rec, each.output) in model.spared:
        hint = Hint("take ", start, " out of .spare(), and feed ", end, " from it only")
    else:
        hint = Hint("feed ", end, " from ", start, " only")
    outputs = dict.fromkeys(output for channel in rec.channels for output in channel.values())
    return [
        finding(
            "wrong-test-output",
            _at(model, {(rec, each.name, False)}),
            _at(model, {(rec, output, False)}),
            problem=f"{_pin(rec, output)} feeds {name}, and {name} has a test output "
            f"of its own, {_pin(rec, each.output)}.",
            hint=hint,
            level="warning",
        )
        for output in outputs
        if (point := _point(model, rec, output)) in each.sources and point != own
    ]


def _fed(
    model: Model, circuit: Circuit, rec: DeviceRec, channel: Mapping[str, str]
) -> list[_Input]:
    """Return each input of *channel* that has a source, with the contacts on the way to it."""
    found = []
    for name, output in channel.items():
        end = _point(model, rec, name)
        if end is None:
            continue
        points = _reached(circuit.poles, {end}, circuit.sources)
        sources = points & circuit.sources
        way = [each for each in circuit.poles if points.issuperset(each.ends)]
        for cut in points:
            # A pole that the sources and the input reach only through one point is on a branch.
            kept = _reached(way, (sources | {end}) - {cut}, {cut})
            way = [each for each in way if kept.issuperset(each.ends)]
        contacts: dict[DeviceRec, set[PoleKey]] = {}
        for pole in way:
            # A fuse or a breaker is no contact, and a pole between two sources is on no way.
            if isinstance(pole.part, Contact) and not sources.issuperset(pole.ends):
                device = pole.rec.named_part(pole.key.name)[0]
                contacts.setdefault(device, set()).add(pole.key)
        if sources:
            found.append(_Input(name, output, end, sources, contacts))
    return found


def _reached(poles: Collection[Pole], starts: Set[int], ends: Set[int]) -> set[int]:
    """Return the points that *poles* join to *starts*, and stop at each point in *ends*."""
    reached, last = set(starts), set(starts)
    while last := last - ends:
        ways = [way for pole in poles for way in (pole.ends, pole.ends[::-1])]
        last = {far for near, far in ways if near in last} - reached
        reached |= last
    return reached


def _node(model: Model, rec: DeviceRec, part: str) -> int:
    """Return the node of the pin of *part*, a test output or an input of *rec*."""
    return model.collected.pin(rec, rec.parts[part].pin_names[0])


def _point(model: Model, rec: DeviceRec, part: str) -> int | None:
    return model.point_of.get(_node(model, rec, part))


def _pin(rec: DeviceRec, part: str) -> str:
    """Return how a message names the pin of *part*: `SR1:S12`."""
    return rec.pin_text(rec.parts[part].pin_names[0])


def _at(model: Model, sides: Set[tuple[DeviceRec, str, bool]]) -> Where:
    """Return where a row first names one of *sides*, or where a `.pin()` call wires it."""
    blocks = [block for sheet in model.project.sheets for block in sheet.body]
    named = [el for block in blocks for el in elements(block)]
    rows = [el.where for el in named if (el.device, el.part, el.nc) in sides]
    pins = {(rec, pin) for rec, part, _ in sides for pin in rec.parts[part].pin_names}
    calls = [
        what_at(decl)
        for decl in model.project.pin_decls
        if any((decl.device, pin) in pins for pin in decl.pins)
    ]
    return min(rows or calls, key=_spot, default=min((rec.where for rec, _, _ in sides), key=_spot))


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
