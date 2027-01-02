"""Build a recorded project: collect its connections, resolve them, and run the checks.

`build(project)` reads only the recorded project, the lock and a nickname
file if you give one, in three passes:

1. `collect()` (connect.py) lists every connection that the rows, the
   `.pin()` declarations, mounting, supplied links and device options ask
   for. It joins nothing.
2. `resolve()` (resolve.py) works out the points, the bonds to earth, the
   wires, the names and the terminals from the complete list.
3. Each check in `CHECKS` (checks/) reads the resolved model and returns its
   findings. With no error, each check in `ADVICE` does too. `place()`
   (carets.py) then reads the source line and the caret of each finding, and
   writes the names of the drawing file in its hint.

With a nickname file, `join_nicknames()` (nicknames.py) also joins the
file's names to the I/O channels of the built project, and compares them.

The result is a BuiltProject: plain data that every output reads.

The order of rows, sheets and declarations never changes which pins share a
point, or which findings the build reports. Devices, strips and cables sort
by tag (`Device.order()`) and rails by name, so the place where one is
declared changes no choice among equal answers. Two devices with one tag keep
the order of their declarations, and `duplicate-tag` reports them. The order
changes only these:

- A choice among equal answers, until the lock holds it: the derived
  numbers and the new terminal picks.
- The screws that the wires of a `chain()` join. Its rows are wired in the order
  that you write them.
- Where a thing is drawn: the number of a sheet without `number=` or with the
  number of another sheet, the page that a row lands on, the place of each
  figure on its page, the row that a terminal's zone cites, the row that
  draws a wire into a shared pin of a block device, the row that draws a
  terminal that several rows bring one wire into, the terminal that a feed of
  a whole bank prints when it shares a wire with several rows, the wire that
  owns a line that several runs share, and the rows that join a span. So the
  `sheet-number` finding, and the findings that `package()` reports on a
  page, can change too.
- Where a finding points: its line, and the order of the names in its message.
- The comment that a channel's Name falls back to in the I/O list: the first
  `comment()` among the rows that name the channel.
- Whether a `.mount()` call is `mount-late`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import assert_never

from ferrule.another_panel import panels
from ferrule.built import (
    BOX,
    BuiltBond,
    BuiltCord,
    BuiltCords,
    BuiltDevice,
    BuiltFreePin,
    BuiltFreePins,
    BuiltGroup,
    BuiltInterlock,
    BuiltLimit,
    BuiltLink,
    BuiltLoad,
    BuiltMotor,
    BuiltNote,
    BuiltPart,
    BuiltPlace,
    BuiltPoint,
    BuiltProject,
    BuiltProtection,
    BuiltRail,
    BuiltSpareCores,
    BuiltStripTerminal,
    BuiltSupply,
    BuiltTerminal,
    BuiltWire,
    drawn_cords,
    first_sheets,
    place_order,
    row_pins,
)
from ferrule.capacity import group_currents, load_text
from ferrule.carets import place, reader
from ferrule.checks import run_checks
from ferrule.checks.colors import circuit_unnamed, green_not_earth, outside_unknown
from ferrule.checks.details import detail_unused
from ferrule.colors import ShopColors
from ferrule.connect import collect
from ferrule.cords import Mounted, chain, land
from ferrule.data import nfpa_colors, with_tolerances
from ferrule.feeders import interlocks
from ferrule.findings import Finding, Where
from ferrule.ids import BankId, CoreId, NodeId, PinId, RailId, SupplyId, TerminalId, WireId
from ferrule.lock import draft_note, lock_path, other_locks, read_lock
from ferrule.model import Model, ModelWire
from ferrule.motors import motors
from ferrule.nicknames import Joined, join_nicknames, read_nicknames
from ferrule.numbering import Starts
from ferrule.parts import Contact, Part, Through, is_contact_set, lone_returns
from ferrule.project import BusPower, DeviceRec, RecordedProject, name_order
from ferrule.protection import (
    Protection,
    needed_gauge,
    protections,
    rating_amps,
    standard_rating,
)
from ferrule.quantities import Unusable
from ferrule.resolve import resolve
from ferrule.sheets import Drawing, built_cables, row_ways
from ferrule.spares import lead_notes
from ferrule.symbols import NAMES
from ferrule.totals import SupplyTotal, supply_totals
from ferrule.volts import point_voltage, voltages
from ferrule.wire_colors import WireColor, wire_colors
from ferrule.wire_details import Stated, settled


def build(
    project: RecordedProject,
    lock: str | Path | None = None,
    nicknames: str | Path | None = None,
    colors: ShopColors | None = None,
    starts: Starts | None = None,
) -> BuiltProject:
    """Return the built project for *project*, keeping the wires in *lock*.

    *lock* defaults to the lock named after the drawing file, such as
    `pump.ferrule.lock`. A missing lock is an empty one. Then an info names
    each other lock in the folder that has no drawing. The build writes nothing:
    `write_lock()` makes the lock fit the drawing.

    *nicknames* is the path of a CLICK nickname file, or None for none
    (`ferrule.nicknames`). The build keeps the nickname of each channel
    for the I/O list. It adds a warning for each wired channel that the
    file does not name, for each name on a channel that no row wires, and
    for each address that two channels state.

    *colors* are the shop colors of the project's ferrule.toml, which
    `ferrule.config.preset()` reads. None gives the colors of NFPA 79. The
    build adds a warning for each line there whose circuit no part names, and
    for each line that makes a wire green that is not a ground wire. When the
    drawing doesn't say which supply stays live when the main switch is off,
    the build adds an info that asks.

    The build numbers the new wires in sequence, and it doesn't read `wire_numbers` of the
    project's ferrule.toml. Only the `ferrule` command does, because a number that names a
    line needs the pages. It passes *starts*, which `ferrule.wirestarts.starts()` returns.
    """
    others: list[Finding] = []
    if lock is None and project.file is not None:
        lock = lock_path(project.file)
        others = other_locks(project.file)
    read = read_lock(lock)
    collected = collect(project)
    model = resolve(project, collected, read, starts)
    recorded = [*project.findings, *read.findings, *collected.findings]
    checked = run_checks(model, recorded)
    shop = colors or nfpa_colors()
    colored = wire_colors(model, shop)
    checked += circuit_unnamed(model, shop) + green_not_earth(model, shop, colored)
    checked += detail_unused(model, shop) + outside_unknown(model, shop)
    built = built_project(model, colored)
    built.panels = panels(model, shop)
    built.draft_note = draft_note(built)
    texts = dict(project._sources)
    if read.path is not None and read.text:
        texts[str(read.path)] = read.text
    named = Joined()
    if nicknames is not None:
        file = read_nicknames(nicknames)
        named = join_nicknames(
            built, file, {rec.tag: rec.where for rec in project.devices if rec.tagged}
        )
        if file.text is not None:
            texts[file.file] = file.text
    built.nicknames = named.names
    built.channel_names = named.channel_names
    findings = place(
        [*recorded, *checked, *named.findings],
        reader(texts),
        project.names,
    )
    # A source used in several rows can repeat a finding word for word.
    unique = list(dict.fromkeys([*findings, *others]))
    built.findings = sorted(unique, key=lambda f: (f.where.file, f.where.line))
    return built


def _bus_text(bus: BusPower | None) -> str | Unusable | None:
    """Return the host's part that carries the power of *bus*, as `BuiltLoad.bus` writes it."""
    if bus is None:
        return None
    match bus.host:
        case DeviceRec() as host:
            return f"{host.tag}.{bus.part}"
        case Unusable() as why:
            return why
        case other:
            assert_never(other)


def built_project(model: Model, colored: Sequence[WireColor]) -> BuiltProject:
    """Return the plain data of *model*, without findings. *colored* has the color of each wire."""
    project = model.project
    col = model.collected
    nodes = col.nodes
    worked = voltages(model)
    fed = worked.feeds
    guarded = protections(model)
    rail_ids: dict[int, RailId | SupplyId] = {}
    for p in model.points:
        for n in p.rails:
            # The node of a rail has a `RailId`, and the node of a supply output a `SupplyId`.
            made = nodes[n].id
            assert isinstance(made, RailId | SupplyId), made
            rail_ids[n] = made
    points = [
        BuiltPoint(
            id=p.id,
            name=p.name,
            origin=p.origin,
            pins=tuple(model.id(n) for n in p.nodes if nodes[n].kind in ("pin", "terminal")),
            rails=tuple(rail_ids[n] for n in p.rails),
            wired=p.wired,
            as_names=p.as_names,
            supplies=tuple(sorted({f.name for f in fed.get(p.index, ())})),
            volts=point_voltage(fed.get(p.index, frozenset())),
            protection=tuple(sorted({g.rec.tag for g in guarded if p.index in g.points})),
        )
        for p in model.points
    ]
    drawn = [
        BuiltLoad(
            device=load.rec.tag,
            part=load.rec.tag_part(load.part),
            points={
                pin: model.points[model.point_of[node]].id if node in model.point_of else None
                for pin in load.pins
                for node in (col.pin(load.rec, pin),)
            },
            volts=None if load.across is None else load.across.voltage,
            supplies=() if load.across is None else load.across.sources,
            draw=load.draw,
            amps=load.amps,
            bus=_bus_text(load.bus),
        )
        for load in worked.loads
    ]
    drawing = Drawing(model)
    chained = {index for c, index in model.wire_of if c.chain is not None}
    wires = [
        BuiltWire(
            number=model.points[w.point].name,
            start=model.end_ids(w)[0],
            end=model.end_ids(w)[1],
            kind="jumper" if w.connection.kind == "jumper" else "wire",
            sheet=drawing.number(asker.sheet),
            file=asker.where.file,
            line=asker.where.line,
            point=model.points[w.point].id,
            chain=index in chained,
            drawn=_drawn(model, w, drawing.mounted),
            id=wire_id,
            places=(drawing.places(a), drawing.places(b)),
            ways=ways,
            color=color.text,
            gauge=_values(gauge),
            wire_kind=_values(kind),
            mark=_mark(color, *gauge, *kind),
        )
        for (index, w), wire_id, asker, (a, b), ways, color, gauge, kind in zip(
            enumerate(model.wires),
            drawing.wire_ids,
            drawing.askers,
            model.places,
            row_ways(model),
            colored,
            settled(model, "gauge"),
            settled(model, "kind"),
            strict=True,
        )
    ]
    # The places where wires end, for the spare cores of a pre-made cable (`_cords`).
    landed = {end for wire in wires for end in (wire.start, wire.end)}
    # A device with no tag that takes the tag of another is listed on that device.
    fitted: dict[int, list[DeviceRec]] = {}
    for rec in sorted(project.devices, key=DeviceRec.order):
        if rec.lender is not None:
            fitted.setdefault(id(rec.lender), []).append(rec)

    # An optional earth pin with no wire is on no list.
    left_out = {
        model.id(node)
        for rec in project.devices
        for name, pin in rec.pins.items()
        if pin.spare and pin.function == "Earth"
        for node in (col.pin(rec, name),)
        if node not in model.point_of
    }

    def device(rec: DeviceRec) -> BuiltDevice:
        on = {
            name: model.points[model.point_of[node]].id if node in model.point_of else None
            for name in rec.pins
            for node in (col.pin(rec, name),)
            if model.id(node) not in left_out
        }
        # A part of a device shown on another prints its pins beside the host's symbols.
        shown = (rec.shown_on or rec).tag
        parts = tuple(
            BuiltPart(
                rec.built_name(name),
                part.role,
                _shown(rec, part.pin_names, shown),
                _listed(rec.symbol_of(name)),
                part.address,
                is_contact_set(part),
                delay=part.delay,
                turn=part.turn if isinstance(part, Contact) else None,
                relay=None if (relay := rec.relay_of(name)) is None else relay.name,
                poles=_pole_ids(rec, part, nc=False),
                nc=_pole_ids(rec, part, nc=True),
                color=rec.color_of(name),
            )
            for name, part in rec.parts.items()
        ) + tuple(_block_parts(rec))
        # The recorder still names the contacts of a block that a mistake keeps off the device.
        have = {part.name for part in parts}
        moves = {
            mover: tuple(name for name in moved if name in have)
            for mover, moved in rec.moves.items()
        }
        # A device whose mounting has a mistake has no hosts.
        hosts = tuple(host.tag for host in rec.hosts) if id(rec) in col.fits else ()
        cords = _cords(rec, model, landed)
        return BuiltDevice(
            tag=rec.tag,
            type=rec.type,
            description=rec.description,
            part=rec.part,
            maker=rec.maker,
            catalog=rec.catalog,
            generic=rec.generic,
            location=rec.location_name,
            host=hosts[0] if len(hosts) == 1 else None,
            hosts=hosts,
            parts=parts,
            points=on,
            values=with_tolerances(rec.values),
            drawn_as=rec.drawn_as,
            sides=dict(rec.sides),
            leads=dict(rec.leads),
            pinned=drawing.pins(rec),
            numbers=_numbers(rec),
            seated=_seated(rec),
            plugs=_plugs(rec, cords),
            cords=cords,
            lands=_lands(rec, model),
            moves=moves,
            returns=lone_returns(rec.parts, rec.pins),
            declared_at=rec.where,
            fitted=tuple(device(other) for other in fitted.get(id(rec), [])),
            included_with=None if rec.included_with is None else rec.included_with.tag,
            settings=dict(rec.settings),
            tagged=rec.tagged or rec.lender is not None,
            module=rec.module,
            premade=rec.premade,
            cores=tuple(rec.cores),
            gauge=None if rec.gauge is None else str(rec.gauge),
        )

    # A device that takes its tag from a strip, such as a ZIPLink cable, is listed on its own.
    devices = [
        device(rec) for rec in project.devices if rec.lender is None or rec.lender.type == "Strip"
    ]
    rails = [
        BuiltRail(
            r.name,
            r.is_earth,
            r.voltage,
            r.where.file,
            r.where.line,
            r.neutral,
            r.to_neutral,
            r.supply_names,
            r.location.name if r.location is not None else None,
        )
        for r in project.rails
    ]
    terminals = [
        BuiltTerminal(p.strip.tag, p.number, p.key, p.origin)
        for p in sorted(model.picks.all, key=lambda p: (p.strip.tag, name_order(str(p.number))))
    ]
    # The line of a `chain()` into the pin of a `.pin()` can't draw the wire of the `.pin()` too.
    passed = model.chained_past
    pinned = {id(by) for pin, _, by in model.fed_twice if by.b == pin or id(by) in passed}
    built = BuiltProject(
        project=project.name,
        file=project.file,
        fed_twice=[drawing.wire_ids[index] for c, index in model.wire_of if id(c) in pinned],
        highest_used=model.highest_used,
        title_block=project.title_block.stated(),
        declared_at=project.declared_at,
        points=points,
        wires=wires,
        bonds=[BuiltBond(model.points[b.other].id, model.points[b.earth].id) for b in model.bonds],
        links=[BuiltLink(link.device, link.pins, link.fitted) for link in model.links],
        interlocks=[
            BuiltInterlock(rec.called, tuple(host.tag for host in rec.hosts), rec.where)
            for rec in interlocks(model.project, model.collected)
        ],
        devices=devices,
        rails=rails,
        loads=drawn,
        groups=[
            BuiltGroup(
                g.rec.tag,
                g.name,
                g.group.parts,
                g.group.common,
                g.group.output,
                _limit(g.per_point),
                _limit(g.per_common),
                tuple(c.built for c in g.currents),
                None if g.common is None else g.common.built,
            )
            for g in group_currents(model)
        ],
        supplies=[
            BuiltSupply(
                device=t.pair.rec.tag,
                parts=t.pair.parts,
                volts=t.pair.voltage,
                unit=t.unit,
                total=t.total,
                counted=tuple(load_text(load) for load in t.counted),
                uncounted=tuple(x.text for x in t.left),
                rating=_supply_rating(t)[0],
                source=_supply_rating(t)[1],
            )
            for t in supply_totals(model)
        ],
        protections=[_protection(model, g) for g in guarded],
        motors=[
            BuiltMotor(
                device=m.rec.tag,
                part=m.part,
                hp=m.horsepower,
                volts=m.volts,
                phases=m.phases,
                flc=m.flc,
                source=None if m.source is None else m.source.cite,
                fla=m.fla,
                contactors=tuple(r.tag for r in m.contactors),
                overloads=tuple(r.tag for r in m.overloads),
            )
            for m in motors(model)
        ],
        spares=[pin for pin in model.spares if pin not in left_out],
        notes=_notes(model, landed, drawing.mounted.users),
        terminals=terminals,
        sheets=drawing.sheets(),
        cables=built_cables(project.cables),
        lock_text=model.lock.text,
        lock_after=model.lock_after,
        lock_read=model.lock_read,
        lock_wires=model.lock_wires,
        strips=drawing.strips(),
        ties=[
            (a, b)
            for c in model.connections
            if c.kind == "mount" and (a := model.id(c.a)) != (b := model.id(c.b))
        ],
        on_screws={
            pin: screw
            for rec in project.devices
            for name in rec.pins
            if (pin := rec.pin_id(name)) != (screw := rec.screw_id(name))
        },
    )
    built = replace(built, wires=[*built.wires, *_bars(built)])
    return replace(built, free_pins=_free_pins(built), spare_cores=_spare_cores(built))


def _free_pins(built: BuiltProject) -> list[BuiltFreePins]:
    """Return the pins of each ZIPLink cable of *built* that no row draws, with the sheet that draws them.

    A row that names a pin of the card draws the pin of the cable that
    the card's pin is in (`row_pins`, `drawn_cords`). Every other pin of
    the cable is free, whether a wire ends at its module terminal or not.
    The cable is plugged in at both ends, so a page draws each free pin
    joined to its module terminal and to the card's pin. Sam ruled this
    on 2026-12-18: "we need to show them WIRED to the click, not not
    connected. They are connected."

    Each free pin stands on one sheet: the one whose rows draw the nearest
    pin of the same cable. The distance counts in the order of the cable's
    pins (`BuiltCord.cores`). That is the order of the places on the
    connector of the card, with each empty place. Of two pins at the same
    distance, the earlier one counts. A pin that two sheets draw counts for
    the lower number. A row that names only the module's terminal, such as
    `ZL1.X2`, draws no pin of the cable.

    A cable that no row draws a pin of is left out, because no sheet draws
    the cable. The box of the card shows its pins.
    """
    cords = drawn_cords(built)
    if not cords:
        return []
    every = {(cord.tag, cord.type): cord for each in cords.values() for cord in each.cords}
    # The strip or the device that each cable's wires land in. Its end of a core is the
    # terminal, and the other end is the card's pin.
    hosts: dict[tuple[str, str], set[str]] = {}
    for each in cords.values():
        assert isinstance(each.lands, (PinId, TerminalId))
        for cord in each.cords:
            hosts.setdefault((cord.tag, cord.type), set()).add(each.lands.tag)
    # The lowest number of the sheets whose rows draw each core.
    drawn: dict[NodeId, int] = {}
    for sheet in sorted(built.sheets, key=lambda s: s.number):
        for pin in row_pins(built, sheet) & cords.keys():
            for cord in cords[pin].cords:
                drawn.setdefault(cord.pin, sheet.number)
    tied: dict[NodeId, list[NodeId]] = {}
    for a, b in built.ties:
        tied.setdefault(a, []).append(b)
        tied.setdefault(b, []).append(a)
    on = {pin: point.id for point in built.points for pin in point.pins}
    # The wires that end at each place, and whether a row draws that end.
    ending: dict[NodeId, dict[WireId, bool]] = {}
    for wire in built.wires:
        for end, places in zip(wire.drawn or (wire.start, wire.end), wire.places, strict=True):
            rowed = any(place.sheet is not None for place in places)
            ending.setdefault(end, {})[wire.id] = rowed

    def free(core: PinId, host: set[str]) -> BuiltFreePin:
        ends = [
            end
            for end in tied.get(core, [])
            if isinstance(end, (PinId, TerminalId)) and end != core
        ]
        terminal = next((end for end in ends if end.tag in host), None)
        card = next(
            (end for end in ends if isinstance(end, PinId) and end.tag not in {core.tag, *host}),
            None,
        )
        wires = ending.get(core if terminal is None else terminal, {})
        return BuiltFreePin(
            core=core,
            terminal=terminal,
            card=card,
            point=on.get(core),
            wires=tuple(sorted(wires)),
            alone=tuple(sorted(wire for wire, rowed in wires.items() if not rowed)),
        )

    found: list[BuiltFreePins] = []
    for (tag, kind), cord in sorted(every.items()):
        cores = [PinId(tag, marking) for marking in cord.cores]
        used = [(rank, drawn[core]) for rank, core in enumerate(cores) if core in drawn]
        near: dict[int, list[BuiltFreePin]] = {}
        for rank, core in enumerate(cores) if used else ():
            if core not in drawn:
                _, number = min(used, key=lambda pin: (abs(pin[0] - rank), pin[0]))
                near.setdefault(number, []).append(free(core, hosts[tag, kind]))
        found += [BuiltFreePins(tag, kind, at, tuple(pins)) for at, pins in sorted(near.items())]
    return found


def _spare_cores(built: BuiltProject) -> list[BuiltSpareCores]:
    """Return the spare cores of each cable of *built* that have no note, with the one sheet that draws them.

    When a `show=` lists the cable, only the drawing of the cable has them.
    Otherwise they stand on the first sheet whose rows draw a core of the
    cable (`first_sheets`). A cable that neither draws is left out.

    A core with a note is no spare core here. The first sheet whose rows
    draw the cable prints its note, also when a `show=` lists the cable.
    """
    used = {end for wire in built.wires for end in (wire.start, wire.end)}
    noted = {CoreId(note.tag, core) for note in built.notes for core in note.cores}
    first = first_sheets(built)
    sheets = sorted(built.sheets, key=lambda s: s.number, reverse=True)
    shown = {tag: sheet.number for sheet in sheets for tag in sheet.show}
    found: list[BuiltSpareCores] = []
    for cable in built.cables:
        cores = tuple(c for c in cable.cores if CoreId(cable.tag, c) not in used | noted)
        number = shown.get(cable.tag, first.get(cable.tag))
        if cores and number is not None:
            found.append(BuiltSpareCores(cable.tag, number, cable.tag in shown, cores))
    return found


def _bars(built: BuiltProject) -> list[BuiltWire]:
    """Return the jumper bars of each bank of *built*, as wires of the kind "bar".

    A bar joins two terminals of a bank that wires end at and that stand
    next to each other in the strip's order among such terminals, so the
    bars chain the bank's terminals from the first that a wire uses to the
    last: TB:1 to TB:2, TB:2 to TB:3. A terminal between them that no wire
    uses is under the bar too. A wire that a row draws between the same
    two terminals does not stand for the bar: the bar is part of the bank
    and runs beside it, and its id then ends in `#bar`. A bar has no
    number and no sheet, the lock holds none, and the wire list leaves it
    out. Its file and line are the strip's. Both of its ends are on the
    places of the wires' ends at the terminal that it runs into, since a
    line from a bank on a sheet starts at the bar into the sheet's first
    terminal of it, from the cell of the terminal before or from a name of
    it.

    A wire that lands on the bank itself, such as "TB:P", lands there
    because the bank was full (`strip-too-small`). The bank's pin stands
    for the terminal that the bank lacks, so a bar runs into it from the
    last terminal of the chain.
    """
    ends = {end for wire in built.wires for end in (wire.start, wire.end)}
    # A bar whose id would print like the id of a wire is set apart by "#bar". The wire ids of
    # a build differ in their text (`sheets.wire_ids`), so the bar's must differ from them too.
    printed = {str(wire.id) for wire in built.wires}
    # The places of the wires' ends at each terminal.
    at: dict[NodeId, set[BuiltPlace]] = {}
    for wire in built.wires:
        for end, places in zip(wire.drawn or (wire.start, wire.end), wire.places, strict=True):
            at.setdefault(end, set()).update(places)
    found: list[BuiltWire] = []
    for strip in built.strips:
        markings = {t.marking for t in strip.terminals}
        banks: dict[str, list[BuiltStripTerminal]] = {}
        for terminal in strip.terminals:
            if terminal.bank is not None:
                banks.setdefault(terminal.bank, []).append(terminal)
        for bank, terminals in banks.items():
            pins = list(dict.fromkeys(TerminalId(strip.tag, t.marking) for t in terminals))
            used: list[TerminalId | BankId] = [pin for pin in pins if pin in ends]
            if not used:
                continue
            # The span of the bars: the used run, from the first terminal that a wire uses to the
            # last, with the spares between them under the bars. The whole bank is `chain = pins`.
            chain = used
            # A full bank's own pin stands for the next terminal to add, so the chain goes on into it.
            whole = BankId(strip.tag, bank)
            if bank not in markings and whole in ends:
                chain = [*chain, whole]
            # A `TerminalId` holds the strip's tag and the marking, not the bank. When two banks
            # of a strip repeat a marking, their terminals share an id. A wire to the other
            # bank's terminal then counts here too. The point is None when this bank's terminal
            # is on no point.
            point = next(t.point for t in terminals if TerminalId(strip.tag, t.marking) in ends)
            for start, end in zip(chain, chain[1:], strict=False):
                wire_id = WireId(start, end)
                into = tuple(sorted(at.get(end, ()), key=place_order))
                found.append(
                    BuiltWire(
                        number=None,
                        start=start,
                        end=end,
                        kind="bar",
                        sheet=None,
                        file=strip.file,
                        line=strip.line,
                        point=point,
                        id=replace(wire_id, bar=True) if str(wire_id) in printed else wire_id,
                        places=(into, into),
                    )
                )
    return found


def _drawn(model: Model, wire: ModelWire, mounted: Mounted) -> tuple[NodeId, NodeId] | None:
    """Return the ends of *wire* as the page draws them, or None when they are its own ends.

    A plug pin that prints as the socket pin under it, such as a relay's pin
    in a base, has the socket pin's id. A row that draws a wire to it draws
    the wire's own ends. The page draws the pre-made cables of a pin up
    to where its wire lands (`Mounted.lands`). Take a row that draws a wire to a
    CLICK card's X1 in a ZIPLink cable. The drawn end is the wire's own
    end, the module's terminal X1, not the card's pin.

    The page draws no lead of a cordset apart from the sensor. So a wire
    that ends at the lead CB:BK of a cordset with a tag of its own has the
    sensor's pin, such as PX1:BK, as its drawn end (`Mounted.leads`).
    """
    own = model.end_ids(wire)
    # An end on a bank is the terminal that the build picked, as it is on the wire's own ends.
    rows = (
        own
        if wire.drawn is None
        else (model.end_id(wire, wire.drawn.a), model.end_id(wire, wire.drawn.b))
    )

    def end(row: NodeId, own: NodeId) -> NodeId:
        return own if mounted.lands.get(row) == own else mounted.leads.get(row, row)

    drawn = (end(rows[0], own[0]), end(rows[1], own[1]))
    return drawn if drawn != own else None


def _block_parts(rec: DeviceRec) -> list[BuiltPart]:
    """Return the parts that the blocks mounted on *rec* add, under the names that rows use on *rec*.

    Each pin has the name that it is shown with under the tag of *rec*. A
    block whose labels clash is shown under its own tag, so its pins are
    named `AUX1:53` there. A pin that sits in a socket has the name of the
    socket pin, such as 5 for the coil pin A1 of the first relay in R5-8.
    Each part draws the symbol of its family on *rec* (`DeviceRec.symbol_of`), so a
    contact block on an e-stop draws the mushroom.
    """
    out = []
    for name, (owner, key) in rec.names.items():
        if owner is rec or owner.named_on is not rec:
            continue
        part = owner.parts[key]
        pins = _shown(owner, part.pin_names, rec.tag)
        symbol = _listed(owner.symbol_of(key))
        contact = is_contact_set(part)
        relay = rec.relay_at(name)
        # The rows draw the part under the same tag and name (`ferrule.sheets`).
        shown_as = None if owner.shown_on is rec else (owner.tag, owner.built_name(key))
        out.append(
            BuiltPart(
                name,
                part.role,
                pins,
                symbol,
                part.address,
                contact,
                delay=part.delay,
                relay=None if relay is None else relay.name,
                poles=_pole_ids(owner, part, nc=False),
                nc=_pole_ids(owner, part, nc=True),
                shown_as=shown_as,
                color=owner.color_of(key),
            )
        )
    return out


def _numbers(rec: DeviceRec) -> dict[str, str]:
    """Return the connector pin number of each pin of *rec*'s connector, under the name it prints.

    A sensor's pin prints as the lead that it sits on at the end of its
    chain, such as BK on a cordset or 4 on an extension, so the map uses
    that name. Only the sensor's own connector counts, so a cordset that
    gives a sensor's color to another pin can't change its number. A face
    whose `numbers=` has a mistake holds stand-ins, so the map leaves it out.
    """
    found: dict[str, str] = {}
    for face in rec.attach.values():
        if face.kind != "connector" or not face.plug or face.misnumbered:
            continue
        if face.numbers is not None:
            for pin, number in zip(face.pins, face.numbers, strict=True):
                found[rec.pin_id(pin).pin] = number
    return found


def _seated(rec: DeviceRec) -> dict[str, str]:
    """Return the name that the page prints for each pin of *rec* that sits in a socket of its tag.

    A sensor's BU on a cordset prints as the cordset's lead, and a relay's
    A1 in a socket prints as the socket's screw. A pin in no such socket
    is left out.
    """
    return {name: found.pin for name in rec.pins if (found := rec.pin_id(name)).pin != name}


def _lands(rec: DeviceRec, model: Model) -> dict[str, NodeId]:
    """Return the flying lead that the wire of each plug pin of *rec* lands on, by the name that the page prints.

    A sensor's BN in a field box lands on the BN lead of the box's home run
    (`Model.lead_of`). A pin whose wire lands anywhere else is left out.
    """
    col = model.collected
    return {
        rec.pin_id(name).pin: model.id(lead)
        for name in rec.pins
        if (lead := model.lead_of.get(col.pin(rec, name))) is not None
    }


def _plugs(rec: DeviceRec, cords: dict[str, BuiltCords]) -> dict[str, int]:
    """Return how many molded plugs the lead of each pin of *rec* meets, under the name that the page prints.

    A pin counts when its first seat (`DeviceRec.seats`) is out of a plug
    of kind "connector", the kind of a `Connector`'s pin table. It counts
    1 for that plug, and 1 more for each pre-made cable of *cords* whose
    own molded plug meets the next piece outward (`BuiltCord.plug`). So a
    sensor's lead on a cordset counts 1, and on an extension in a
    bulkhead's receptacle 2. A plug of any other kind, such as a CLICK
    card's connector in a ZIPLink cable, counts nothing. A pin with no
    such plug is left out.
    """
    found: dict[str, int] = {}
    for name in rec.pins:
        seat = rec.seats.get(name)
        if seat is not None and any(
            face.kind == "connector" and face.plug and rec.partner(key) is seat[0]
            for key, face in rec.attach.items()
        ):
            shown = rec.pin_id(name).pin
            under = cords.get(shown)
            found[shown] = 1 + (0 if under is None else sum(c.plug for c in under.cords))
    return found


def _molded(rec: DeviceRec, socket: DeviceRec) -> bool:
    """Say whether a molded plug of *rec* goes into *socket*: a plug face of the kind "connector"."""
    return any(
        face.kind == "connector" and face.plug and rec.partner(key) is socket
        for key, face in rec.attach.items()
    )


def _cords(rec: DeviceRec, model: Model, landed: set[NodeId]) -> dict[str, BuiltCords]:
    """Return the pre-made cables that the wire of each pin of *rec* runs through, by the name that the page prints.

    The cables are the sockets under the pin that are pre-made cables, from
    the pin outward, as `DeviceRec.seats` chains them. The wire lands where
    the chain ends: on the first socket that is no pre-made cable, such as
    a ZIPLink module's terminal, or on the last cable's pin. When the
    flying lead of a home run plugs in at that socket, the wire lands on
    the lead instead (`Model.lead_of`). *landed* holds every end of a wire
    of the build, so a cable's pin is spare when the place where its chain
    ends is not in it. A pin with no such cable is left out.
    """
    found: dict[str, BuiltCords] = {}
    col = model.collected
    for name in rec.pins:
        cords: list[tuple[DeviceRec, str]] = []
        end, at = chain(rec, name, cords)
        if not cords:
            continue
        lead = model.lead_of.get(col.pin(*cords[-1]))
        lands = land(model, end, at) if lead is None else model.id(lead)
        built: list[BuiltCord] = []
        for k, (cord, pin) in enumerate(cords):
            outer = cords[k + 1][0] if k + 1 < len(cords) else cord.seats.get(pin, (None, ""))[0]
            pins = tuple(cord.cores)
            spares = tuple(each for each in pins if land(model, *_end(cord, each)) not in landed)
            built.append(
                BuiltCord(
                    tag=(cord.shown_on or cord).tag,
                    type=cord.type,
                    description=cord.description or cord.part,
                    core=_core(model, cord, pin),
                    pin=land(model, cord, pin),
                    cores=tuple(_core(model, cord, each) for each in pins),
                    spares=tuple(_core(model, cord, each) for each in spares),
                    plug=outer is not None and _molded(cord, outer),
                )
            )
        found[rec.pin_id(name).pin] = BuiltCords(tuple(built), lands, end.premade)
    return found


def _notes(model: Model, landed: set[NodeId], users: dict[int, DeviceRec]) -> list[BuiltNote]:
    """Return the notes of the spare conductors, one for each text on each tag.

    *landed* holds every end of a wire of the build. A conductor with a
    wire has no note here, and `spare-connected` reports it. A lead of a
    cordset prints by the device whose pins go through the cordset
    (*users*, from `Mounted`).
    """
    project = model.project
    stated: list[tuple[str, str, str, Where]] = []
    for cable in project.cables:
        for key, pin in cable._rec.pins.items():
            spare = cable._spares.get(key)
            if spare is None or spare.note is None or land(model, cable._rec, key) in landed:
                continue
            stated.append((cable.tag, spare.note, pin.text, spare.where))
    by_lead = lead_notes(project)
    for rec in project.devices:
        tag = users.get(id(rec), rec).tag
        for name in rec.pins:
            if (id(rec), name) not in by_lead or land(model, *_end(rec, name)) in landed:
                continue
            text, decl = by_lead[id(rec), name]
            stated.append((tag, text, _core(model, rec, name), decl.where))
    found: dict[tuple[str, str], BuiltNote] = {}
    for tag, text, core, at in stated:
        note = found.setdefault((tag, text), BuiltNote(tag, text, (), at.file, at.line))
        found[tag, text] = replace(note, cores=(*note.cores, core))
    return list(found.values())


def _end(cord: DeviceRec, pin: str) -> tuple[DeviceRec, str]:
    """Return the socket and its pin where the chain from pin *pin* of the pre-made cable *cord* ends."""
    return chain(cord, pin, [])


def _core(model: Model, cord: DeviceRec, pin: str) -> str:
    """Return the name that the page prints for pin *pin* of the pre-made cable *cord*, such as BK.

    A pin of an extension on a cordset prints as the cordset's lead, with
    any tag on either piece. A pin of a cable that ends in a device or a
    strip, such as a ZIPLink cable, prints as its own id does.
    """
    end = _end(cord, pin)
    found = land(model, *(end if end[0].premade else (cord, pin)))
    return found.pin if isinstance(found, PinId) else pin


def _shown(rec: DeviceRec, pins: tuple[str, ...], tag: str) -> tuple[str, ...]:
    """Return how a part of *rec* prints each of *pins* beside the symbols of *tag*.

    A pin prints as its id (`DeviceRec.pin_id`), so a plug pin in a socket
    under the same tag prints as the socket pin, such as R5-8's screw 5 for
    the coil pin A1 of its first relay. An id under another tag prints whole.
    """
    ids = [rec.pin_id(pin) for pin in pins]
    return tuple(found.pin if found.tag == tag else str(found) for found in ids)


def _pole_ids(rec: DeviceRec, part: Part, nc: bool) -> tuple[tuple[PinId, PinId], ...]:
    """Return the ids of the two pins of each pole of *part* of *rec*.

    With *nc*, they are the poles of the normally closed side of a contact.
    Only a Through part has poles.
    """
    if not isinstance(part, Through):
        return ()
    poles = part.nc if nc else part.poles
    return tuple((rec.pin_id(first.name), rec.pin_id(last.name)) for first, last in poles)


def _listed(symbol: str) -> str:
    """Return *symbol* when every symbol set lists it, and `BOX` otherwise.

    The check `symbol-unknown` reports the name that the device type writes.
    """
    return symbol if symbol in NAMES else BOX


def _values(stated: Sequence[Stated]) -> str | None:
    """Return the values of *stated* as the wire list prints them, or None when there are none."""
    return ", ".join(dict.fromkeys(str(each.value) for each in stated)) or None


def _mark(color: WireColor, *details: Stated) -> tuple[str, ...]:
    """Return the words that a page prints beside a wire: each detail that is an exception."""
    words = [color.text] if color.stated and color.text else []
    return (*words, *(str(each.value) for each in details if each.exception))


def _protection(model: Model, found: Protection) -> BuiltProtection:
    """Return *found* as the built project writes it."""
    amps = rating_amps(found)
    minimum = found.minimum
    return BuiltProtection(
        device=found.rec.tag,
        part=found.part,
        rating=amps,
        source=None
        if amps is None or found.rating is None
        else f"{found.rating.file}:{found.rating.line}",
        poles=tuple(pole.built for pole in found.poles),
        points=tuple(p.id for p in model.points if p.index in found.points),
        minimum=minimum,
        fuse_rating=None if minimum is None else standard_rating(minimum, fuse=True),
        breaker_rating=None if minimum is None else standard_rating(minimum, fuse=False),
        gauge=None if amps is None else needed_gauge(amps),
    )


def _limit(found: BuiltLimit | Unusable | None) -> BuiltLimit | None:
    """Return a group's rating as the built project writes it.

    A rating that can't be given in amps is None, and the capacity check
    reports it as `rating-value`.
    """
    match found:
        case BuiltLimit() | None:
            return found
        case Unusable():
            return None
        case other:
            assert_never(other)


def _supply_rating(total: SupplyTotal) -> tuple[float | None, str | None]:
    """Return the rating of *total* in its unit and the file and line that state it.

    Both are None when nothing states a rating. Both are None too when the
    rating can't be given in the unit, and the capacity check reports it as
    `rating-value`.
    """
    match total.limit:
        case int() | float() as limit if total.rating is not None:
            return limit, f"{total.rating.file}:{total.rating.line}"
        case int() | float() | Unusable() | None:
            return None, None
        case other:
            assert_never(other)
