"""Pick a terminal for each wire that lands on a strip, when no row names the terminal.

There are two cases. A bare strip in a row, such as `TB4`, gets one of the
strip's separate terminals. Each wire on a bank, such as `TB2.P`, gets one of
the bank's terminals. A pick changes no point and no wire.

A row can also name one terminal of a bank, such as `TB2[3]`. That wire
gets no pick. The code counts it on its terminal before it reads the lock
and makes new picks.

New picks go left to right, in source order. The lock keeps each pick:

- A separate terminal is keyed by its strip and what it is wired to:
  `TB4 LS1:14 PLC1:X1`. When some of its wires change, it keeps its number if
  only one entry can be its own. A finding then says what key to write.
- A wire on a bank is keyed by the bank and the other end of the wire:
  `TB2:P LS1:13`.

The build never picks a terminal that an entry names, even when the entry
matches nothing in the drawing. A finding reports such an entry.

The build never picks a terminal that `.spare()` marks, and a lock entry
that names one is wrong. Its empty side is for a wire that the drawing
does not show.

The build never picks a terminal that mounting ties to a pin, such as a
terminal of a ZIPLink module, because the terminal carries that pin. A row
names such a terminal itself, such as `ZL1.X2`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ferrule.connect import groups
from ferrule.ids import BankId, NodeId, PinId, StripId, TerminalId
from ferrule.project import DeviceRec, Element

if TYPE_CHECKING:
    from ferrule.resolve import Model, ModelWire
    from ferrule.strips import BankRec, Strip


@dataclass(frozen=True)
class Pick:
    """A terminal that the build picked, as its strip marks it, with its key in the lock."""

    strip: DeviceRec
    number: int | str
    key: str
    new: bool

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

    `bare` maps the node of a bare strip to its pick. `banks` maps a wire and
    the bank node that it lands on to the wire's pick. `no_free` lists, for
    each strip, the bare strips that found no free terminal, whether
    mounting ties the strip's terminals to pins, and how a row names the
    tied terminal on the point of one of those rows, or None when there is
    none. `no_room` lists,
    for each bank node, the wires that found no room. `no_comb` lists the
    banks that have no room for the combs beside them. `alike` lists the bare
    strips that the lock could not tell apart. `wrong` lists the lock entries
    of bare strips that the build cannot use, and `wrong_banks` those of wires
    on a bank. `marked` maps each lock entry to the marked terminal that it
    names, such as "TB:1". `rewired` lists each
    lock entry whose terminal has other wires, with the key that it should
    have. `stale` lists the lock entries that match
    nothing in the drawing. `named` lists the lock keys of wires whose
    terminal a row names. Their entries fill no terminal. `full` lists the
    terminals of banks that rows name and that have too many wires.
    """

    bare: dict[int, Pick] = field(default_factory=dict)
    banks: dict[tuple[ModelWire, int], Pick] = field(default_factory=dict)
    no_free: list[tuple[DeviceRec, list[Element], bool, str | None]] = field(default_factory=list)
    no_room: dict[int, list[ModelWire]] = field(default_factory=dict)
    no_comb: list[tuple[DeviceRec, BankRec]] = field(default_factory=list)
    alike: list[list[Element]] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)
    wrong_banks: list[str] = field(default_factory=list)
    marked: dict[str, str] = field(default_factory=dict)
    rewired: list[tuple[str, str]] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    named: list[str] = field(default_factory=list)
    full: list[Full] = field(default_factory=list)

    @property
    def all(self) -> list[Pick]:
        return [*self.bare.values(), *self.banks.values()]


@dataclass(frozen=True)
class Locked:
    """A `[terminals]` entry of the lock, read against the drawing.

    `key` is the entry's key as the lock writes it, and `number` is the
    terminal that it names. `pins` holds each device pin that the key names
    after its strip. The key names a pin when a run of its words after the
    strip is the pin's text, and no other end prints that text. A rail named
    LS1:2 and the pin LS1:2 print alike, so a key with the text LS1:2 names
    neither of them. A run inside a longer run that an end prints names
    nothing either: in "Tank LS1:2", the run LS1:2 is part of the pin of the
    device Tank LS1.
    """

    key: str
    number: str
    pins: frozenset[PinId]


def pick(model: Model) -> None:
    """Pick the terminals of *model*, and store them in `model.picks`."""
    strips = [strip for strip in model.project.strips if strip._rec.parts]
    ons: list[StripId | BankId] = [StripId(s._rec.tag) for s in strips]
    ons += [BankId(s._rec.tag, bank.name) for s in strips for bank in s._banks]
    entries = _read(model, ons)
    used: set[str] = set()
    for strip in strips:
        used |= _separate(model, strip, entries[StripId(strip._rec.tag)])
    # A wire between a bank and a bare strip is keyed by the number that the strip got.
    for strip in strips:
        rec = strip._rec
        spares = {
            TerminalId(rec.tag, rec.parts[p].pins[0].text)
            for p in strip._spares
            if p not in rec.separate
        }
        used |= _banks(model, rec, strip._banks, strip._combs, entries, spares)
    model.picks.stale = [key for key in model.lock.terminals if key not in used]


def _read(model: Model, ons: list[StripId | BankId]) -> dict[StripId | BankId, dict[str, Locked]]:
    """Read each `[terminals]` entry of the lock, by the strip or the bank in *ons* that it starts with.

    This is the one place that parses the text of a `[terminals]` key. A key
    starts with a strip's tag or a bank, such as TB2:P, and a space. A tag
    may have a space, so "TB 1" also starts with "TB ". When several starts
    fit, the entry goes to the longest. An entry that starts with no strip
    or bank in *ons* is left out, and the build reports it as stale.
    """
    starts = {f"{on} ": on for on in ons}
    printed: dict[str, set[NodeId]] = {}
    for node in model.collected.nodes:
        printed.setdefault(node.text, set()).add(node.id)
    entries: dict[StripId | BankId, dict[str, Locked]] = {on: {} for on in ons}
    for key, number in model.lock.terminals.items():
        fits = [start for start in starts if key.startswith(start)]
        if not fits:
            continue
        start = max(fits, key=len)
        # An end's text may have a space too, so each run of words may be one end.
        words = key[len(start) :].split(" ")
        size = len(words)
        spans = [(i, j) for i in range(size) for j in range(i + 1, size + 1)]
        ends = {(i, j) for i, j in spans if " ".join(words[i:j]) in printed}
        # A run inside a longer run that an end prints is part of that end's text.
        outer = [(i, j) for i, j in ends if not any(a <= i and j <= b for a, b in ends - {(i, j)})]
        named = [
            next(iter(ids)) for i, j in outer if len(ids := printed[" ".join(words[i:j])]) == 1
        ]
        pins = frozenset(id_ for id_ in named if isinstance(id_, PinId))
        entries[starts[start]][key] = Locked(key, number, pins)
    return entries


def _separate(model: Model, strip: Strip, entries: dict[str, Locked]) -> set[str]:
    """Pick a terminal for each bare *strip* in the rows, and return the *entries* they match."""
    col, picks, rec = model.collected, model.picks, strip._rec
    bare = [n for n, el in col.bare.items() if el.device is rec]
    ends = {n: wired for n in bare if (wired := _ends_of(model, n))}
    same: dict[tuple[str, ...], list[int]] = {}
    for node, wired in ends.items():
        same.setdefault(tuple(sorted(col.nodes[n].text for n in wired)), []).append(node)
    for nodes in same.values():
        if len(nodes) > 1:
            picks.alike.append([col.bare[node] for node in nodes])
            for node in nodes:
                del ends[node]
    keys = {
        node: " ".join([rec.tag, *(col.nodes[n].text for n in wired)])
        for node, wired in ends.items()
    }
    match = _match(model, entries, ends, keys)
    named = {n for _, n, *_ in col.lands} | {n for _, n in col.taps}
    named |= {col.pin(rec, part) for part in strip._spares if part in rec.separate}
    # A terminal that mounting ties to a plug's pin carries that pin, so it is never free.
    named |= col.tied.keys()
    marks = {key: marking for marking, key in strip._keys.items()}
    # The lock holds the text of each marking.
    unnamed = {str(marks[k]): marks[k] for k in strip._pickable if col.pin(rec, k) not in named}
    spares = {str(marks[part]) for part in strip._spares if part in rec.separate}
    taken: set[str] = set()
    for node, key in match.items():
        number = entries[key].number
        if number in spares:
            picks.marked[key] = f"{rec.tag}:{number}"
            continue
        if number not in unnamed or number in taken:
            picks.wrong.append(key)
            continue
        taken.add(number)
        picks.bare[node] = Pick(rec, unnamed[number], key, new=False)
        if key != keys[node]:
            picks.rewired.append((key, keys[node]))
    locked = {entry.number for entry in entries.values()}
    free = [mark for text, mark in unnamed.items() if text not in locked]
    short: list[int] = []
    for node, key in keys.items():
        if node in match:
            continue
        if free:
            picks.bare[node] = Pick(rec, free.pop(0), key, new=True)
        else:
            short.append(node)
    # `bare-strip` reports a bare strip with no terminal that the build may pick.
    if short and strip._pickable:
        tied = any(col.pin(rec, part) in col.tied for part in strip._pickable)
        near = _tied_name(model, strip, [ends[node] for node in short])
        picks.no_free.append((rec, [col.bare[node] for node in short], tied, near))
    return set(match.values())


def _tied_name(model: Model, strip: Strip, wired: list[tuple[int, ...]]) -> str | None:
    """Return how a row names the terminal of *strip* that mounting ties to an end of *wired*.

    A row that runs to `PLC1.x[2]` means `ZL1.X2`, the terminal that the
    cable ties to that pin. Return None when no tied terminal is on the
    point of an end that *wired* lists, because any other tied terminal
    carries another pin.
    """
    col, rec = model.collected, strip._rec
    parts = {col.pin(rec, part): part for part in rec.separate}
    tied = [node for node in parts if node in col.tied]
    find = groups([(c.a, c.b) for c in col.connections if c.kind == "mount"])
    by_group = {find(node): node for node in reversed(tied)}
    near = [by_group[find(n)] for ends in wired for n in ends if find(n) in by_group]
    return strip._row_name(parts[near[0]]) if near else None


def _match(
    model: Model,
    entries: dict[str, Locked],
    ends: dict[int, tuple[int, ...]],
    keys: dict[int, str],
) -> dict[int, str]:
    """Return the lock entry of each bare strip that has one.

    An entry with the strip's key goes first. After that, an entry and a strip
    match when the entry names a device pin that the strip is wired to
    (`Locked.pins`), and neither has such a pin in common with another entry
    or strip that is still left.
    """
    match = {node: key for node, key in keys.items() if key in entries}
    nodes = model.collected.nodes
    pairs = [
        (node, key)
        for node, wired in ends.items()
        for key, entry in entries.items()
        if node not in match
        and key not in keys.values()
        and any(nodes[n].id in entry.pins for n in wired)
    ]
    of_node = Counter(node for node, _ in pairs)
    of_key = Counter(key for _, key in pairs)
    return match | {n: key for n, key in pairs if of_node[n] == of_key[key] == 1}


def _ends_of(model: Model, node: int) -> tuple[int, ...]:
    """Return what the bare strip *node* is wired to, the end that the row comes from first.

    The text of another bare strip is its tag, because its number may change.
    """
    text = [n.text for n in model.collected.nodes]
    ends = [(w.connection.a, w.connection.b) for w in model.wires]
    into = sorted((a for a, b in ends if b == node), key=lambda n: text[n])
    return (*into, *sorted((b for a, b in ends if a == node), key=lambda n: text[n]))


def _banks(
    model: Model,
    rec: DeviceRec,
    listed: list[BankRec],
    combs: list[tuple[str, str]],
    entries: dict[StripId | BankId, dict[str, Locked]],
    spares: set[TerminalId],
) -> set[str]:
    """Pick a terminal for each wire on a bank of *rec*, and return the lock entries they match.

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
    # Each wire on a bank, by its key, with the terminals that it may land on.
    lands: dict[str, tuple[ModelWire, int, tuple[int, ...]]] = {}
    joins: list[str] = []
    # The wires on each terminal that a row names, by its node.
    named: dict[int, list[ModelWire]] = {}
    # The keys that the lock may still hold from before a row named the terminal.
    old: list[str] = []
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
            if far in col.bare and far not in picks.bare:
                continue
            key = f"{model.text(bank)} {model.text(far)}"
            others = [b for b in places_of if b != bank and joined(b) == joined(bank)]
            if beside in others:
                # A wire that joins two banks stays on both of them.
                joins.append(key)
                others = []
            lands[key] = (wire, bank, sum((places_of[b] for b in others), places_of[bank]))
    # If a wire that the build picks a terminal for has the same key, the entry is that wire's.
    picks.named += [key for key in dict.fromkeys(old) if key not in lands]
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
        if left:
            combs_on = tuple(combed[n] for n in places)
            picks.full.append(Full(rec, of_node[bank], at, tuple(wires), combs_on, int(have)))
    for place, mark in enumerate(marks):
        if TerminalId(rec.tag, str(mark)) in spares:
            room[place] = min(room[place], 0)
    locked = [
        entry
        for bank in places_of
        for entry in entries[BankId(rec.tag, of_node[bank].name)].values()
    ]
    for entry in locked:
        key, text = entry.key, entry.number
        if key in picks.named:
            continue
        wire, bank, allowed = lands.get(key, (None, 0, tuple(room)))
        place = next((n for n in allowed if str(marks[n]) == text and room[n] > 0), None)
        if place is not None:
            room[place] -= 1
            if wire is not None:
                picks.banks[wire, bank] = Pick(rec, marks[place], key, new=False)
        elif wire is not None and TerminalId(rec.tag, text) in spares:
            picks.marked[key] = f"{rec.tag}:{text}"
        elif wire is not None:
            picks.wrong_banks.append(key)
    # `joins` goes first, because those wires have only one bank to land on.
    for key in dict.fromkeys([*joins, *lands]):
        wire, bank, allowed = lands[key]
        if key in lock.terminals:
            continue
        place = next((n for n in allowed if room[n] > 0), None)
        if place is None:
            picks.no_room.setdefault(bank, []).append(wire)
        else:
            room[place] -= 1
            picks.banks[wire, bank] = Pick(rec, marks[place], key, new=True)
    return lands.keys() & lock.terminals.keys()
