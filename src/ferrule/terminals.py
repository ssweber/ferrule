"""Pick a terminal of a bank for each wire that a row lands on the bank as a whole.

A row that names a bank, such as `TB2.P`, leaves the terminal to the build.
Each wire on the bank gets one of the bank's terminals. A pick changes no
point and no wire. A row never names a whole strip, so the build never picks
a separate terminal.

A row can also name one terminal of a bank, such as `TB2[3]`. That wire
gets no pick. The code counts it on its terminal before it reads the lock
and makes new picks.

New picks go left to right, in source order. The lock keeps each pick, keyed
by the bank and the other end of the wire: `TB2:P LS1:13`.

The build never picks a terminal that an entry names, even when the entry
matches nothing in the drawing. A finding reports such an entry.

The build never picks a terminal that `.spare()` marks, and a lock entry
that names one is wrong. Its empty side is for a wire that the drawing
does not show.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ferrule.connect import groups
from ferrule.ids import BankId, TerminalId
from ferrule.project import DeviceRec

if TYPE_CHECKING:
    from ferrule.resolve import Model, ModelWire
    from ferrule.strips import BankRec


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

    `banks` maps a wire and the bank node that it lands on to the wire's
    pick. `no_room` lists, for each bank node, the wires that found no room.
    `no_comb` lists the banks that have no room for the combs beside them.
    `wrong_banks` lists the lock entries of wires on a bank that the build
    cannot use. `marked` maps each lock entry to the marked terminal that it
    names, such as "TB:1". `stale` lists the lock entries that match
    nothing in the drawing. `named` lists the lock keys of wires whose
    terminal a row names. Their entries fill no terminal. `full` lists the
    terminals of banks that rows name and that have too many wires.
    """

    banks: dict[tuple[ModelWire, int], Pick] = field(default_factory=dict)
    no_room: dict[int, list[ModelWire]] = field(default_factory=dict)
    no_comb: list[tuple[DeviceRec, BankRec]] = field(default_factory=list)
    wrong_banks: list[str] = field(default_factory=list)
    marked: dict[str, str] = field(default_factory=dict)
    stale: list[str] = field(default_factory=list)
    named: list[str] = field(default_factory=list)
    full: list[Full] = field(default_factory=list)

    @property
    def all(self) -> list[Pick]:
        return list(self.banks.values())


@dataclass(frozen=True)
class Locked:
    """A `[terminals]` entry of the lock: its key as the lock writes it, and the terminal that it names."""

    key: str
    number: str


def pick(model: Model) -> None:
    """Pick the terminals of *model*, and store them in `model.picks`."""
    strips = [strip for strip in model.project.strips if strip._rec.parts]
    ons = [BankId(s._rec.tag, bank.name) for s in strips for bank in s._banks]
    entries = _read(model, ons)
    used: set[str] = set()
    for strip in strips:
        rec = strip._rec
        spares = {
            TerminalId(rec.tag, rec.parts[p].pins[0].text)
            for p in strip._spares
            if p not in rec.separate
        }
        used |= _banks(model, rec, strip._banks, strip._combs, entries, spares)
    model.picks.stale = [key for key in model.lock.terminals if key not in used]


def _read(model: Model, ons: list[BankId]) -> dict[BankId, dict[str, Locked]]:
    """Read each `[terminals]` entry of the lock, by the bank in *ons* that it starts with.

    This is the one place that parses the text of a `[terminals]` key. A key
    starts with a bank, such as TB2:P, and a space. When several banks fit,
    the entry goes to the longest. An entry that starts with no bank in *ons*
    is left out, and the build reports it as stale.
    """
    starts = {f"{on} ": on for on in ons}
    entries: dict[BankId, dict[str, Locked]] = {on: {} for on in ons}
    for key, number in model.lock.terminals.items():
        fits = [start for start in starts if key.startswith(start)]
        if fits:
            entries[starts[max(fits, key=len)]][key] = Locked(key, number)
    return entries


def _banks(
    model: Model,
    rec: DeviceRec,
    listed: list[BankRec],
    combs: list[tuple[str, str]],
    entries: dict[BankId, dict[str, Locked]],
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
