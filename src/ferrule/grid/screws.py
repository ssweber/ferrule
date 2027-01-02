"""Find the screw that the build starts or lands each wire on.

A sheet names a screw only where the build lands a wire on it. `Screws`
answers that from the built project alone: the far end of a wire, whether
a pin is a terminal or a core, the screws that the lines under a rail
start at, and how a sheet writes a screw. `ferrule.grid.compose` asks it
where a line starts and where a Return pin lands, and `ferrule.grid.spans`
asks it where a wire of a cable lands. It also gives the number of a
point, the rails that give their name to one, and the name that a pin prints.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Sequence
from typing import TYPE_CHECKING, TypeAlias, TypeGuard, assert_never

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    cutting,
    part_refs,
)
from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    PinId,
    RailId,
    SupplyId,
    TerminalId,
    tag_of,
)

if TYPE_CHECKING:
    from ferrule.ids import WireId

Body = BuiltPower | BuiltRow | BuiltEnd
StripEnd: TypeAlias = TerminalId | BankId | CoreId
"""An end of a wire on a strip or a cable: a terminal, a whole bank or a core."""
Outs: TypeAlias = "tuple[NodeId | None, ...]"
"""The point of each line that leaves an item."""


def dashed(end: NodeId) -> str:
    """Return *end* as an arrow and a figure write it, such as "R3-A1"."""
    tag = tag_of(end)
    return str(end) if tag is None else f"{tag}-{str(end)[len(tag) + 1 :]}"


def pin_name(pin: NodeId) -> str:
    """Return the name that a glyph prints at *pin*: the pin, the marking or the core, else the whole id."""
    match pin:
        case PinId(_, name) | TerminalId(_, name) | BankId(_, name) | CoreId(_, name):
            return name or str(pin)
        case RailId() | SupplyId():
            return str(pin)
        case _:
            assert_never(pin)


def pins(item: BuiltItem) -> list[BuiltPinAt]:
    """Return every pin of the parts in *item*, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [pin for line in item.pins for pin in line]
        case BuiltLines():
            return [pin for place in item.places for pin in pins(place)]
        case BuiltBranches():
            return [pin for each in item.items for pin in pins(each)]
        case _:
            return []


class Screws:
    """Answer what a sheet asks about a screw, from the wires, strips and cables of a build."""

    def __init__(self, built: BuiltProject) -> None:
        self.built = built
        self.points = {p.id: p for p in built.points}
        # How a page writes each lead of a cordset, with the sensor's tag.
        self.leads: dict[NodeId, str] = {}
        # The sensor of each lead that no pin of the sensor is on, such as WH. The id of the
        # lead can have a tag of the cordset's own.
        self.spare_leads: dict[NodeId, str] = {}
        for d in built.devices:
            for name, cords in () if d.premade else d.cords.items():
                if cords.flying:
                    last = cords.cords[-1]
                    self.leads[PinId(d.tag, name)] = f"{d.tag} {last.core}"
                    used = {each.cords[-1].core for each in d.cords.values()}
                    for core in (core for core in last.cores if core not in used):
                        lead = PinId(last.tag, core)
                        self.leads.setdefault(lead, f"{d.tag} {core}")
                        self.spare_leads.setdefault(lead, d.tag)
        self.wires = {w.id: w for w in built.wires}
        # The point of each rail and supply, by the name that a row gives it.
        self.rails = {rail.name: p.id for p in reversed(built.points) for rail in p.rails}
        # For each point that is a rail, by its id: the rails and supplies that have the point's
        # name.
        self.rail_ids: dict[NodeId, tuple[RailId | SupplyId, ...]] = {
            p.id: tuple(rail for rail in p.rails if rail.name == p.name)
            for p in built.points
            if p.origin == "rail" and p.name
        }
        self.cables = {c.tag for c in built.cables}
        self.strips = {s.tag for s in built.strips} | self.cables
        self.markings = {s.tag: {t.marking for t in s.terminals} for s in built.strips}
        self.banks = {s.tag: {t.bank for t in s.terminals if t.bank} for s in built.strips}
        self.terminals = {s.tag: s.terminals for s in built.strips}
        self.ends = {end for w in built.wires for end in (w.drawn or (w.start, w.end))}
        self.bars = {w.end: w for w in built.wires if w.kind == "bar"}
        # A full bank's own pin stands after the bank's last terminal, where its bar comes from,
        # so it sorts there among the screws of a line.
        self.order: dict[NodeId, float] = {}
        for s in built.strips:
            for i, t in enumerate(s.terminals):
                if t.bank and t.bank not in self.markings[s.tag]:
                    self.order[BankId(s.tag, t.bank)] = i + 0.5
                self.order[TerminalId(s.tag, t.marking)] = i
        self.bank_of: dict[NodeId, BankId] = {}
        for s in built.strips:
            for t in s.terminals:
                if t.bank:
                    bank = BankId(s.tag, t.bank)
                    # When two banks have one marking, the build lands the wires on the first bank.
                    self.bank_of.setdefault(TerminalId(s.tag, t.marking), bank)
                    self.bank_of[bank] = bank
        # One id for each place of a jumper bar: the terminals of a bank, the bank itself, and
        # the banks that a comb joins to it.
        self.bar_of: dict[NodeId, NodeId] = dict(self.bank_of)
        for s in built.strips:
            for a, b in s.combs:
                near, far = self.one(BankId(s.tag, a)), self.one(BankId(s.tag, b))
                self.bar_of |= {pin: far for pin, bar in self.bar_of.items() if bar == near}
        # The plug pins whose wires land on one flying lead are one place with the lead, as
        # the terminals of a bank are with its bar. So each sensor in a field box draws the
        # one wire of the home run's lead at its own pin (`BuiltDevice.lands`).
        for d in built.devices:
            self.bar_of |= {PinId(d.tag, name): lead for name, lead in d.lands.items()}
        # The places of each bar.
        self.on_bar: dict[NodeId, set[NodeId]] = defaultdict(set)
        for pin, bar in self.bar_of.items():
            self.on_bar[bar] |= {pin, bar}
        # The other ends of the wires at each bar or pin (`one`), and the two ends of each wire that
        # joins two terminals of one bar.
        self.wired: dict[NodeId, set[NodeId]] = defaultdict(set)
        self.tied: set[frozenset[NodeId]] = set()
        for w in built.wires:
            ends = w.drawn or (w.start, w.end)
            start, end = map(self.one, ends)
            self.wired[start].add(end)
            self.wired[end].add(start)
            if w.kind != "bar" and set(ends) <= self.bank_of.keys() and start == end:
                self.tied.add(frozenset(ends))

    def one(self, pin: NodeId) -> NodeId:
        """Return the id that stands for every place of the jumper bar that *pin* is on, or *pin*."""
        return self.bar_of.get(pin, pin)

    def near(self, pin: BuiltPinAt) -> set[NodeId]:
        """Return each place on the jumper bar of *pin*, and on each bar that a wire or the row joins to it."""
        bar = self.one(pin.pin)
        bars = {bar} | self.wired[bar] | ({self.one(pin.start)} if pin.start else set())
        return {bar}.union(*(self.on_bar.get(each, {each}) for each in bars))

    def exact(self, pin: NodeId) -> NodeId:
        """Return *pin* when it is a terminal or a bank, and the place of any other pin (`one`).

        So the plug pins whose wires land on one flying lead stay one place,
        and each terminal of a jumper bar is a place of its own.
        """
        return pin if pin in self.bank_of else self.one(pin)

    def place(self, pin: NodeId) -> float:
        """Return where *pin* stands on its strip, or -1 when it is no terminal of one.

        A bank's own pin stands just after the bank's last terminal.
        """
        return self.order.get(pin, -1)

    def in_bank(self, pin: NodeId, bank: BankId) -> bool:
        """Say whether *pin* is a terminal of *bank*, such as TB:P, or the bank itself."""
        return self.bank_of.get(pin) == bank

    def homes(self, blocks: Sequence[BuiltPower]) -> dict[tuple[int, NodeId], int]:
        """Return the block whose rail each item of *blocks* leaves, by the item and the jumper bar of the bank.

        A block that starts at a bank is a rail, and its rows pass their
        own terminals of the bar. An item is told by its `id()`, a bar by
        `one`, and the block by its `id()`. A block goes on from a line of
        its bank that is around it. It also goes on from the line that it
        hangs on, when that line is on its point and leaves no other bank.
        Such a block is no rail of its own.
        """
        found: dict[tuple[int, NodeId], int] = {}

        def walk(item: Body, here: dict[NodeId, int], lines: dict[BankId, int], on: Outs) -> None:
            # *here* holds the rails that a row can leave, by the bar. *lines* holds the banks whose
            # lines are around *item*, each with its rail or 0. *on* holds the points of the line
            # into *item*.
            if isinstance(item, BuiltPower):
                here, into = {}, on
                for ref in (ref for source in item.sources for ref in part_refs(source)):
                    if isinstance(ref, BuiltBankRef) and ref.pins:
                        bank = BankId(ref.device, ref.part)
                        home = lines.get(bank, 0 if ref.pins[0][0].point in into else id(item))
                        lines = {**lines, bank: home}
                        here |= {self.one(bank): home} if home else {}
                leaving = [box(source, self.rails) for source in item.sources]
            else:
                leaving = [header(item.items, self.rails)] if isinstance(item, BuiltRow) else []
            found.update({(id(item), bar): home for bar, home in here.items()})
            if isinstance(item, BuiltEnd):
                return
            if isinstance(item, BuiltPower) or cutting(item.items):
                left = {bank for each in leaving for bank in self._banks(each)}
                lines = lines | {bank: here.get(self.one(bank), 0) for bank in left}
                # A block from another bank doesn't go on from the line of a bank.
                on = () if left else tuple(out for each in leaving for out in _outs(each))
            for each in item.body:
                walk(each, here, lines, on)

        for block in blocks:
            walk(block, {}, {}, ())
        return found

    def outs(self, items: Sequence[BuiltItem]) -> Outs:
        """Return the points of the lines that leave the last of *items*."""
        return _outs(header(items, self.rails))

    def _banks(self, found: Box) -> set[BankId]:
        """Return the bank of each terminal that a line leaves *found* from."""
        if found.kind in ("series", "parallel"):
            last = found.boxes[-1:] if found.kind == "series" else found.boxes
            return {bank for each in last for bank in self._banks(each)}
        refs = part_refs(found.item) if found.item is not None else []
        pins_ = [line[-1].pin for ref in refs for line in ref.pins if line]
        return {bank for pin in pins_ if (bank := self.bank_of.get(pin)) is not None}

    def ends_of(self, wire: WireId) -> tuple[NodeId, ...]:
        """Return both ends of *wire*, as the rows draw the wire, or none when the build has no such wire."""
        found = self.wires.get(wire)
        return () if found is None else (found.drawn or (found.start, found.end))

    def begin(self, pin: BuiltPinAt, lands: NodeId | None = None) -> NodeId | None:
        """Return the place where the line that a row draws into *pin* starts, or None.

        That is the other end of its wire, but for a row of a `chain()` (`BuiltPinAt.start`).
        The wire can end at *lands*, where the pre-made cable of the pin lands.
        """
        return pin.start or self.far(pin.wire, pin.pin) or self.far(pin.wire, lands or pin.pin)

    def far(self, wire: WireId | None, pin: NodeId) -> NodeId | None:
        """Return the end of *wire* that is not *pin*, as the rows draw the wire, or None."""
        found = self.wires.get(wire) if wire is not None else None
        if found is None:
            return None
        start, end = found.drawn or (found.start, found.end)
        if pin not in (start, end) or start == end:
            return None
        return end if start == pin else start

    def wire_to(
        self, pin: NodeId, point: NodeId | None, skip: WireId | None = None
    ) -> WireId | None:
        """Return the id of the wire that a line from *pin* on *point* draws, or None.

        A wire that a row asks for comes before a wire that only a
        declaration asks for, and then the lowest id comes first. The
        wire with the id *skip* does not count.
        """
        found = [
            wire
            for wire in self.built.wires
            if wire.point is not None
            and wire.point == point
            and wire.id != skip
            and pin in (wire.drawn or (wire.start, wire.end))
        ]
        if not found:
            return None
        return min(found, key=lambda wire: (wire.sheet is None, wire.id)).id

    def number(self, point: NodeId | None) -> str | None:
        """Return the name of *point*, which is its rail or its number, or None when it has none."""
        found = self.points.get(point) if point is not None else None
        return found.name if found is not None else None

    def point_text(self, point: NodeId | None) -> str:
        """Return the name of *point*. A point with no name has the text of its id, and no point has "?"."""
        if point is None:
            return "?"
        return self.number(point) or str(self.built.screw(point))

    def text(self, pin: NodeId) -> str | None:
        """Return how a sheet writes *pin*, such as "TB-8" or "PS1 -2", or None when it is no screw.

        A rail and a supply name are not screws. A bank is a
        screw only where a wire of the build ends at it, because the bank
        was full. The sheet writes it as the wire list does, "TB:P". A bank
        that no wire ends at is never a cell, and a line from it starts at
        a name of the bank's rail.
        """
        match pin:
            case BankId() if self.bank(pin):
                return str(pin) if self.landed(pin) else None
            case TerminalId(tag, name) | BankId(tag, name) | CoreId(tag, name):
                return f"{tag}-{name}"
            case PinId(tag, name):
                if (screw := self.built.screw(pin)) != pin:
                    return self.text(screw)
                return self.leads.get(pin, f"{tag} {name}")
            case RailId() | SupplyId():
                return None
            case _:
                assert_never(pin)

    def bank(self, pin: NodeId) -> bool:
        """Say whether *pin* names a whole bank of a strip, such as TB:P, and no terminal of it.

        The build gives a line the bank in place of a terminal when it
        picks none: the bank is full (`strip-too-small`), or no wire of the
        line leaves the bank. A bank whose name is also the marking of a
        terminal of its strip is read as that terminal.
        """
        match pin:
            case BankId(tag, name):
                return name in self.banks.get(tag, ()) and name not in self.markings[tag]
            case _:
                return False

    def bare(self, pin: NodeId) -> bool:
        """Say whether *pin* is a bank that no wire of the build ends at. No cell draws it."""
        return self.bank(pin) and not self.landed(pin)

    def terminal(self, pin: NodeId) -> TypeGuard[StripEnd]:
        """Say whether *pin* is a terminal of a strip, a core of a cable, or a full bank (`text`)."""
        return isinstance(pin, StripEnd) and self.text(pin) is not None

    def part(self, pin: StripEnd) -> str:
        """Return the name that a row gives terminal or core *pin*, such as "[3]"."""
        match pin:
            case TerminalId(tag, name) | BankId(tag, name) | CoreId(tag, name):
                return next(
                    (t.part for t in self.terminals.get(tag, ()) if t.marking == name), name
                )
            case _:
                assert_never(pin)

    def landed(self, pin: NodeId) -> bool:
        """Say whether a wire of the build starts or ends at *pin*."""
        return pin in self.ends

    def tag(self, pin: NodeId) -> str | None:
        """Return the tag that a page writes for *pin*: the sensor's for a spare lead of its cordset."""
        return self.spare_leads.get(pin) or tag_of(pin)

    def on(self, tag: str, point: NodeId | None) -> set[NodeId]:
        """Return the screws of device, strip or cable *tag* that are on *point*."""
        found = self.points.get(point) if point is not None else None
        if found is None:
            return set()
        screws = {p for p in found.pins if self.tag(p) == tag and self.text(p)}
        for terminal in self.terminals.get(tag, ()):
            if terminal.point == point:
                screws.add(TerminalId(tag, terminal.marking))
        return screws

    def joined(self, tag: str, point: NodeId | None, body: Sequence[Body]) -> set[NodeId]:
        """Return the screws of *tag* that a wire joins to a pin on *point* of a part in *body*.

        The parts of nested blocks and of the bodies of rows count. Each pin
        counts the wire that its line draws.
        """
        found: set[NodeId] = set()
        for item in body:
            match item:
                case BuiltPower():
                    found |= self.joined(tag, point, item.body)
                    continue
                case BuiltRow():
                    found |= self.joined(tag, point, item.body)
                    parts: list[BuiltItem] = list(item.items)
                case BuiltEnd():
                    parts = [item.item]
                case _:
                    assert_never(item)
            for pin in (pin for part in parts for pin in pins(part)):
                if pin.point is None or pin.point != point:
                    continue
                far = pin.start or self.far(pin.wire or self.wire_to(pin.pin, point), pin.pin)
                if far is not None and self.tag(far) == tag:
                    found.add(far)
        return found

    def rail(
        self,
        ref: BuiltPartRef,
        point: NodeId | None,
        name: str,
        body: Sequence[Body],
        drawn: Callable[[NodeId], bool] = lambda pin: False,
        ended: Callable[[NodeId], bool] = lambda pin: False,
    ) -> tuple[str, frozenset[NodeId]]:
        """Return the name of a rail from *ref* on *point*, and the screws that the name gives.

        *name* is the name of the point, and *body* holds what hangs on
        the rail. The rail of a strip or a cable gives a screw only when
        every line of *body* that a wire joins to one of its screws uses
        that one screw, as in "TB-8 / N1". Otherwise it gives the tag alone,
        such as "TB / P". The rail of a device gives the pin that *ref*
        lists, when a wire lands on it and the device has more screws on
        the point, such as "PS1 -2 / 0V".

        A line that leaves a terminal which a load, a sense or a feed draws
        has to start at a name of the terminal (*ended* says which do). So
        the rail of a terminal gives that terminal then, when a line uses it.

        A bar of a bank says where the rail comes from.
        Take the first of the strip's screws, in the strip's order, that
        no cell draws yet (*drawn* says which do). When a bar joins it
        to the terminal before, the rail is that terminal, as "TB-6 / 1"
        over a block whose first row takes TB-7.
        """
        tag = ref.device
        if tag in self.strips and body:
            screws = self.joined(tag, point, body)
            firsts = {pin.pin for line in ref.pins for pin in line} & screws
            top = min(firsts, key=self.place, default=None)
            if top is not None and ended(top):
                return f"{self.text(top)} / {name}", frozenset({top})
            first = min((s for s in screws if not drawn(s)), key=self.place, default=None)
            bar = self.bars.get(first) if first is not None else None
            if bar is not None:
                return f"{self.text(bar.start)} / {name}", frozenset({bar.start})
        else:
            screws = {p.pin for line in ref.pins for p in line if self.landed(p.pin)}
        one = next(iter(screws)) if len(screws) == 1 else None
        text = self.text(one) if one is not None else None
        on = self.on(tag, point)
        if tag in self.strips and text is not None and one is not None:
            return f"{text} / {name}", frozenset({one})
        if len(on) > 1:
            if text is None or one is None:
                return f"{tag} / {name}", frozenset()
            return f"{text} / {name}", frozenset({one})
        return f"{tag} / {name}", frozenset(on)

    def lands(
        self,
        pins: Sequence[NodeId],
        wire: WireId | None,
        named: Collection[NodeId] = (),
        skip: WireId | None = None,
        bars: bool = True,
    ) -> list[NodeId]:
        """Return the screws that the wires from *pins* land on, sorted.

        These are the far end of *wire*, and the far end of each wire at
        one of *pins* that only a declaration asks for. No row draws such a
        wire, so the sheet names its far end where the pin's line ends. The
        far end of any other wire counts when it is one of *named*. The
        wire with the id *skip* does not count. With *bars* False, no
        jumper bar counts.
        """
        found: set[NodeId] = set()
        for each in self.built.wires:
            if each.id == skip or (each.kind == "bar" and not bars):
                continue
            asked = each.id == wire or each.sheet is None
            for pin in pins:
                far = self.far(each.id, pin)
                if not asked and far not in named:
                    continue
                if far is not None and far not in pins and self.text(far) is not None:
                    found.add(far)
        return sorted(found)


def _outs(found: Box) -> Outs:
    """Return the points of the lines that leave *found*."""
    while found.kind == "series" and found.boxes:
        found = found.boxes[-1]
    return tuple(found.outs)
