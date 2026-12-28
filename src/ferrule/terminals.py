"""Pick a terminal of a bank for each wire that a row lands on the bank as a whole.

A row that names a bank, such as `TB2.P`, leaves the terminal to the build.
Each wire on the bank gets one of the bank's terminals. A pick changes no
point and no wire. A row never names a whole strip, so the build never picks
a separate terminal.

A row can also name one terminal of a bank, such as `TB2[3]`. That wire
gets no pick. The code counts it on its terminal before it reads the lock
and makes new picks.

A field wire leaves the location of the strip, or ends at a cable core. Every
other wire is a panel wire, also one to a rail outside every `Location` block.

The build picks by line. A line is the wires that arrive at one name in a
`wire()` header, as in `wire(LS1, TB2.P, LS2)`, with the wires that leave from
that name. When several field wires leave, only the first is in the line. Every
other wire is a line of its own. A single wire is one whose end at the bank is
in no `wire()` header, such as each one from `power(TB2.P)`. The lines go in
this order, and otherwise in source order:

1. Feeds, which are the wires that a `feed()` lands on the bank. A wire from
   another bank of the strip comes first, and feeds from the field come before
   the others.
2. The other ends of the wires that join two banks. They can't move to another
   bank.
3. Lines that a feed, a join or the lock began.
4. Lines with a field wire.
5. The panel wires of 3 and 4 that find no room beside their line.
6. The other lines.
7. Single field wires.
8. Single panel wires.

In a line, the panel wires that leave go last.

A line goes to the first terminal with room for all of it, or else with the most
room. Of terminals with equal room, those of its own bank come before those of a
bank that is joined to it. A line with a field wire avoids a terminal that
already has a field wire, while another one has as much room.

A feed or a single wire goes to the first terminal with the fewest wires, and to
a joined bank only when its own bank is full. The build counts the wires that
come into a bank and the wires that leave it apart, so a feed can share its
terminal with the first load. A feed from another bank of the strip goes to the
first terminal with room, whatever is there. When a row such as
`wire(TB2.P, LS2)` uses the same wire from the rail as a `feed()`, that wire is a
feed. A wire that comes into the bank only through a `wire()` header is no feed.

A name such as `TB2["6.."]` is the bank that holds terminal 6. Its terminals are
then in the order 6, 7 and so on, and the ones before 6 come last. A single wire
goes to the first of the terminals with the fewest wires that `TB2["6.."]` put
there. Wires that another name put on a terminal only use up its room. The name
has one count, wherever the file writes it, so a second block with it goes on
where the first one stops. After the feeds, its wires take their turn with the
field lines: the rows that name it in `power()` or `wire()`, then the returns of
`ret=`, each in the order of the file, and the `.pin()` lines last.

When a bank and the banks that are joined to it accept one wire on each
terminal, no wires can share one. Each wire is then a line of its own, and none
counts as a field wire.

The lock keeps each pick, keyed by the bank and the other end of the wire:
`TB2:P LS1:13`. If several ends print the same key, each takes a place, and
the lock saves none of those picks.

The build never picks a terminal that an entry names, even when the entry
matches nothing in the drawing. A finding reports such an entry. An entry
whose key names several ends keeps no terminal free.

The build never picks a terminal that `.spare()` marks, and a lock entry
that names one is wrong. Its empty side is for a wire that the drawing
does not show.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from ferrule.connect import groups
from ferrule.ids import BankId, CoreId, TerminalId
from ferrule.project import DeviceRec, Element

if TYPE_CHECKING:
    from ferrule.resolve import Model, ModelWire
    from ferrule.strips import BankRec

Origin = Literal["derived", "lock", "unkeyed"]


@dataclass(frozen=True)
class Pick:
    """A terminal that the build picked, as its strip marks it, with its key in the lock."""

    strip: DeviceRec
    number: int | str
    key: str
    origin: Origin

    @property
    def id(self) -> TerminalId:
        return TerminalId(self.strip.tag, str(self.number))

    @property
    def text(self) -> str:
        return str(self.id)


@dataclass(frozen=True, eq=False)
class Full:
    """A terminal of a bank that rows name, and that has more wires than it accepts.

    `terminal` is its id, such as TB:3. A marking can
    repeat in a bank. `combs` has one count for each terminal with that
    marking: the number of combs on it. `room` is the number of wires that
    those terminals accept, after the combs.
    """

    strip: DeviceRec
    bank: BankRec
    terminal: TerminalId
    wires: tuple[ModelWire, ...]
    combs: tuple[int, ...]
    room: int


@dataclass
class Picks:
    """The terminals that the build picked, and what it could not pick.

    `banks` maps a wire and the bank node that it lands on to the wire's
    pick. `no_room` lists the wires that found no room, by the nodes of the
    banks that are full. Joined banks share their room, so they are one entry.
    `no_comb` lists the banks that have no room for the combs beside them.
    `wrong_banks` lists the lock entries of wires on a bank that the build
    cannot use. `ambiguous` holds the wires whose ends print one lock key.
    `marked` maps each lock entry to the marked terminal that it
    names, such as "TB:1". `stale` lists the lock entries that match
    nothing in the drawing. `named` lists the lock keys of wires whose
    terminal a row names. Their entries fill no terminal. `full` lists the
    terminals of banks that rows name and that have too many wires.
    """

    banks: dict[tuple[ModelWire, int], Pick] = field(default_factory=dict)
    no_room: dict[tuple[int, ...], list[ModelWire]] = field(default_factory=dict)
    no_comb: list[tuple[DeviceRec, BankRec]] = field(default_factory=list)
    wrong_banks: list[str] = field(default_factory=list)
    ambiguous: dict[str, list[ModelWire]] = field(default_factory=dict)
    marked: dict[str, str] = field(default_factory=dict)
    stale: list[str] = field(default_factory=list)
    named: list[str] = field(default_factory=list)
    full: list[Full] = field(default_factory=list)

    @property
    def all(self) -> list[Pick]:
        return list(self.banks.values())


@dataclass(frozen=True)
class Locked:
    """A `[terminals]` entry and the wire it names, if still in the drawing."""

    key: str
    number: str
    wire: ModelWire | None


def pick(model: Model) -> None:
    """Pick the terminals of *model*, and store them in `model.picks`."""
    strips = [strip for strip in model.project.strips if strip._rec.parts]
    banks = {
        model.collected.pin(s._rec, bank.name): BankId(s._rec.tag, bank.name)
        for s in strips
        for bank in s._banks
    }
    if not banks:
        model.picks.stale = list(model.lock.terminals)
        return
    # A rail named "R1:A1" and the pin A1 of R1 have different nodes. Use
    # their text only to match the lock, never to count places on a bank.
    keys = {}
    for wire in model.wires:
        c = wire.connection
        for bank, far in ((c.a, c.b), (c.b, c.a)):
            if bank in banks:
                keys[wire, bank] = f"{model.text(bank)} {model.text(far)}"
    entries = _read(model, banks, keys)
    for strip in strips:
        rec = strip._rec
        spares = {
            TerminalId(rec.tag, rec.parts[p].pins[0].text)
            for p in strip._spares
            if p not in rec.separate
        }
        _banks(model, rec, strip._banks, strip._combs, keys, entries, spares)


def _read(
    model: Model, banks: dict[int, BankId], keys: dict[tuple[ModelWire, int], str]
) -> dict[int, list[Locked]]:
    """Match a lock entry to a wire only when the key names one end.

    A stale entry still takes a place. Its bank is the longest bank name
    followed by a space at the start of the key.
    """
    ends: dict[str, list[tuple[ModelWire, int]]] = {}
    for end, key in keys.items():
        ends.setdefault(key, []).append(end)
    model.picks.ambiguous = {
        key: [wire for wire, _ in matches] for key, matches in ends.items() if len(matches) > 1
    }
    starts = {f"{name} ": node for node, name in banks.items()}
    entries: dict[int, list[Locked]] = {node: [] for node in banks}
    for key, number in model.lock.terminals.items():
        if key in model.picks.ambiguous:
            continue
        if key in ends:
            ((wire, bank),) = ends[key]
            entries[bank].append(Locked(key, number, wire))
            continue
        model.picks.stale.append(key)
        fits = [start for start in starts if key.startswith(start)]
        if fits:
            entries[starts[max(fits, key=len)]].append(Locked(key, number, None))
    return entries


def _banks(
    model: Model,
    rec: DeviceRec,
    listed: list[BankRec],
    combs: list[tuple[str, str]],
    keys: dict[tuple[ModelWire, int], str],
    entries: dict[int, list[Locked]],
    spares: set[TerminalId],
) -> None:
    """Pick a terminal for each wire on a bank of *rec*.

    A comb takes a place on the two terminals beside it. A wire that joins two
    banks takes a place on each of them. When a bank is full, a wire may go to
    a bank that a comb or a wire joins to it.

    Terminals of one bank may have one marking, so the code counts the wires
    by place on the strip. An entry in the lock names a marking. It goes to
    the first terminal with that marking that has room.

    The code counts each wire whose row names a terminal of the bank first.
    That wire never moves to another terminal or bank. An old lock entry for
    it fills no terminal.

    *spares* holds the terminals that `.spare()` marks, by their ids.
    Only the rows that name such a terminal put wires on it.
    """
    col, picks, lock = model.collected, model.picks, model.lock
    marks = [mark for bank in listed for mark in bank.marks]
    room: dict[int, float] = {}
    fielded: set[int] = set()  # The places that have a field wire.
    places_of: dict[int, tuple[int, ...]] = {}
    for bank in listed:
        places = range(len(room), len(room) + len(bank.marks))
        places_of[col.pin(rec, bank.name)] = tuple(places)
        room |= dict.fromkeys(places, bank.wires)
    of_node = dict(zip(places_of, listed, strict=True))
    # A wire that names a terminal of a bank joins that bank, so each end counts as its bar.
    ends = [(col.bar(c.a), col.bar(c.b)) for c in model.galvanic()]
    joined = groups([(a, b) for a, b in ends if a in places_of and b in places_of])
    combed = Counter[int]()
    for a, b in combs:
        combed[places_of[col.pin(rec, a)][-1]] += 1
        combed[places_of[col.pin(rec, b)][0]] += 1
    for place, count in combed.items():
        room[place] -= count
    for bank, places in zip(listed, places_of.values(), strict=True):
        if any(room[place] < 0 for place in places):
            picks.no_comb.append((rec, bank))
    # Each wire end on a bank, with the terminals that it may land on.
    lands: dict[tuple[ModelWire, int], tuple[int, ...]] = {}
    joins: set[tuple[ModelWire, int]] = set()
    from_field: set[tuple[ModelWire, int]] = set()
    # The wires on each terminal that a row names, by its node.
    named: dict[int, list[ModelWire]] = {}
    single: set[tuple[ModelWire, int]] = set()
    # How many wires come into the bank at each place, and how many others are there.
    # A name that says where to start has its own numbers, under the marking of the start.
    used = Counter[tuple[int, str | None, bool]]()
    # The names in `wire()` headers, and the first field wire that leaves from each of them.
    headers = {el for el, _, verb in col.lands if verb == "wire"}
    first: dict[object, tuple[ModelWire, int]] = {}
    # The panel wires that leave from such a name.
    panel_leaves: set[tuple[ModelWire, int]] = set()
    # The line of each wire end: such a name, or else the end alone.
    line_of: dict[tuple[ModelWire, int], object] = {}
    # The marking of the start for each wire end whose name says one, such as `TB1["6.."]`.
    start: dict[tuple[ModelWire, int], str] = {}
    # The keys that the lock may still hold from before a row named the terminal.
    old: list[str] = []
    # The name in the `feed()` that lands each feed on the bank. A row above the `feed()` can
    # use the same wire, and the connection of the wire then has the name in that row.
    ends_row = {el for el, _, verb in col.lands if verb == "feed"}
    feeds: dict[tuple[ModelWire, int], Element] = {}
    for c, index in model.wire_of:
        if c.b_by in ends_row:
            feeds.setdefault((model.wires[index], c.b), c.b_by)
    for wire in model.wires:
        c = wire.connection
        for at, far in ((c.a, c.b), (c.b, c.a)):
            bank, beside = col.bar(at), col.bar(far)
            if bank not in places_of:
                continue
            if at != bank:
                named.setdefault(at, []).append(wire)
                old += [f"{model.text(bank)} {model.text(n)}" for n in (far, beside)]
                continue
            end = wire, bank
            others = [b for b in places_of if b != bank and joined(b) == joined(bank)]
            if beside in others:
                # A wire that joins two banks stays on both of them.
                joins.add(end)
                others = []
            by, own = c.a_by if at == c.a else c.b_by, places_of[bank]
            fed = feeds.get(end)
            if fed is not None and by is not None and by.start != fed.start:
                # The row above starts at another terminal than the feed, so it is another line.
                by = fed
            if by is not None and by.start is not None:
                # The count goes from the start to the end of the bank, and on at its first place.
                turned = [str(marks[n]) for n in own].index(by.start)
                own = own[turned:] + own[:turned]
                start[end] = by.start
            lands[end] = sum((places_of[b] for b in others), own)
            line_of[end] = end
            if by not in headers and end not in joins:
                single.add(end)
            if all(of_node[b].wires == 1 for b in (bank, *others)):
                continue
            if _in_field(model, wire, bank):
                from_field.add(end)
            if by not in headers:
                continue
            line_of[end] = by
            if at == c.a and c.kind != "or":
                if end not in from_field:
                    panel_leaves.add(end)
                elif first.setdefault(by, end) != end:
                    line_of[end] = end
    # If a wire that the build picks a terminal for has the same key, the entry is that wire's.
    picks.named += [key for key in dict.fromkeys(old) if key in picks.stale]
    for node, wires in named.items():
        bank, at = col.bars[node], model.id(node)
        assert isinstance(at, TerminalId), at
        places = [n for n in places_of[bank] if str(marks[n]) == at.marking]
        have = sum(max(room[n], 0) for n in places)
        left = len(wires)
        for n in places:
            took = min(left, max(room[n], 0))
            room[n] -= took
            left -= int(took)
        used.update((n, None, _arrives(wire, node)) for n in places for wire in wires)
        if any(_in_field(model, wire, node) for wire in wires):
            fielded.update(places)
        if left:
            combs_on = tuple(combed[n] for n in places)
            picks.full.append(Full(rec, of_node[bank], at, tuple(wires), combs_on, int(have)))
    for place, mark in enumerate(marks):
        if TerminalId(rec.tag, str(mark)) in spares:
            room[place] = min(room[place], 0)
    # The places that each line has.
    spots = defaultdict[object, set[int]](set)

    def put(end: tuple[ModelWire, int], place: int, origin: Origin) -> None:
        room[place] -= 1
        used.update((place, name, _arrives(*end)) for name in {None, start.get(end)})
        spots[line_of[end]].add(place)
        if end in from_field:
            fielded.add(place)
        picks.banks[end] = Pick(rec, marks[place], keys[end], origin)

    locked = [(node, entry) for node in places_of for entry in entries[node]]
    for bank, entry in locked:
        key, text, wire = entry.key, entry.number, entry.wire
        if key in picks.named:
            continue
        allowed = lands[wire, bank] if wire is not None else tuple(room)
        place = next((n for n in allowed if str(marks[n]) == text and room[n] > 0), None)
        if place is not None and wire is not None:
            put((wire, bank), place, "lock")
        elif place is not None:
            room[place] -= 1
        elif wire is not None and TerminalId(rec.tag, text) in spares:
            picks.marked[key] = f"{rec.tag}:{text}"
        elif wire is not None:
            picks.wrong_banks.append(key)

    # The wires of each line that have no terminal yet.
    lines: defaultdict[object, list[tuple[ModelWire, int]]] = defaultdict(list)
    for end in lands:
        if keys[end] in picks.ambiguous or keys[end] not in lock.terminals:
            lines[line_of[end]].append(end)

    def turn(end: tuple[ModelWire, int]) -> tuple[bool, int, bool]:
        line = lines[line_of[end]]
        begun = spots[line_of[end]] or not joins.isdisjoint(line)
        after = 2 if end in single else 0
        step = 1 if end in start else 1 + from_field.isdisjoint(line) + after
        return end not in joins, 0 if begun else step, end not in start

    def settle(end: tuple[ModelWire, int]) -> None:
        bank = end[1]
        near, own, left = spots[line_of[end]], places_of[bank], lines[line_of[end]]
        taken = set() if from_field.isdisjoint(left) else fielded

        def rank(n: int) -> tuple[float, ...]:
            count = used[n, start.get(end), _arrives(*end)]
            if end in single or (end in feeds and end not in joins):
                return n not in own, count
            avoid = count if end in start else n in taken
            return n not in near, -min(room[n], len(left)), n not in own, avoid

        place = min((n for n in lands[end] if room[n] > 0), key=rank, default=None)
        left.remove(end)
        if place is None:
            no_room.append(end)
        else:
            put(end, place, "unkeyed" if keys[end] in picks.ambiguous else "derived")

    no_room: list[tuple[ModelWire, int]] = []
    for end in sorted((end for line in lines.values() for end in line if end in feeds), key=turn):
        settle(end)
    # The panel wires go last in their line, so the first field wire is on its terminal.
    by_line = (sorted(line, key=panel_leaves.__contains__) for line in lines.values())
    turns = {end: turn(end) for line in by_line for end in line}
    order = sorted(turns, key=turns.__getitem__)
    late: list[tuple[ModelWire, int]] = []
    for end in (end for end in order if turns[end][1] < 2):
        near = spots[line_of[end]]
        if end in from_field or end in joins or not near or any(room[n] > 0 for n in near):
            settle(end)
        else:
            late.append(end)
    for end in [*late, *(end for end in order if turns[end][1] >= 2)]:
        settle(end)
    # Which wires find no room depends on the order of the rows, but their number at a point
    # doesn't. A wire that joins two banks can't move, so its own bank can be full alone.
    full = {joined(bank) for wire, bank in no_room if (wire, bank) not in joins}
    for wire, bank in no_room:
        point = tuple(b for b in places_of if joined(b) == joined(bank))
        at = point if joined(bank) in full else (bank,)
        picks.no_room.setdefault(at, []).append(wire)


def _arrives(wire: ModelWire, at: int) -> bool:
    """Say whether a row or a branch of an `Or` ends *wire* at *at*, a terminal or a bank."""
    return wire.connection.kind in ("row", "or") and wire.connection.b == at


def _in_field(model: Model, wire: ModelWire, at: int) -> bool:
    """Say whether *wire* is a field wire at its end *at*, a terminal or a bank."""
    c, nodes = wire.connection, model.collected.nodes
    far = nodes[c.b if c.a == at else c.a]
    return isinstance(far.id, CoreId) or far.location not in ("", nodes[at].location)
