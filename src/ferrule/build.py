"""Build a recorded project: collect its connections, resolve them, and run the checks.

`build(project)` reads only the recorded project, the lock and a nickname
file if you give one, in three passes:

1. `collect()` (connect.py) lists every connection that the rows, the
   `.pin()` declarations, mounting, supplied links and device options ask
   for. It joins nothing.
2. `resolve()` (resolve.py) works out the points, the bonds to earth, the
   wires, the names and the terminals from the complete list.
3. Each check in `CHECKS` (checks/) reads the resolved model and returns its
   findings. `place()` (carets.py) then reads the source line and the caret
   of each finding.

With a nickname file, `join_nicknames()` (nicknames.py) also joins the
file's names to the I/O channels of the built project, and compares them.

The result is a BuiltProject: plain data that every output reads.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import assert_never

from ferrule.built import (
    BOX,
    BuiltBond,
    BuiltChain,
    BuiltDevice,
    BuiltGroup,
    BuiltLimit,
    BuiltLink,
    BuiltLoad,
    BuiltMotor,
    BuiltPart,
    BuiltPlace,
    BuiltPoint,
    BuiltProject,
    BuiltProtection,
    BuiltRail,
    BuiltStripTerminal,
    BuiltSupply,
    BuiltTerminal,
    BuiltWire,
    place_order,
)
from ferrule.capacity import group_currents
from ferrule.carets import place, reader
from ferrule.checks import run_checks
from ferrule.connect import collect
from ferrule.ids import BankId, NodeId, RailId, SupplyId, TerminalId, WireId
from ferrule.lock import lock_path, read_lock
from ferrule.motors import motors
from ferrule.nicknames import Joined, join_nicknames, read_nicknames
from ferrule.parts import lone_returns
from ferrule.project import BusPower, DeviceRec, RecordedProject, name_order
from ferrule.protection import (
    Protection,
    needed_gauge,
    point_gauges,
    protections,
    rating_amps,
    standard_rating,
)
from ferrule.quantities import Unusable
from ferrule.resolve import Model, resolve
from ferrule.sheets import Drawing, built_cables
from ferrule.symbols import NAMES
from ferrule.totals import SupplyTotal, supply_totals
from ferrule.volts import point_voltage, voltages


def build(
    project: RecordedProject, lock: str | Path | None = None, nicknames: str | Path | None = None
) -> BuiltProject:
    """Return the built project for *project*, reading the numbers and terminals in *lock*.

    *lock* defaults to `ferrule.lock` next to the drawing file. A missing lock
    is an empty one. The build writes nothing: `write_lock()` adds the new
    numbers and terminals to the lock.

    *nicknames* is the path of a CLICK nickname file, or None for none
    (`ferrule.nicknames`). The build keeps the nickname of each channel
    for the I/O list. It adds a warning for each wired channel that the
    file does not name, for each name on a channel that no row wires, and
    for each address that two channels state.
    """
    if lock is None and project.file is not None:
        lock = lock_path(project.file)
    read = read_lock(lock)
    collected = collect(project)
    model = resolve(project, collected, read)
    checked = run_checks(model)
    built = built_project(model)
    texts = dict(project._sources)
    if read.path is not None and read.text:
        texts[str(read.path)] = read.text
    named = Joined()
    if nicknames is not None:
        file = read_nicknames(nicknames)
        named = join_nicknames(built, file, {rec.tag: rec.where for rec in project.devices})
        if file.text is not None:
            texts[file.file] = file.text
    built.nicknames = named.names
    findings = place(
        [*project.findings, *read.findings, *collected.findings, *checked, *named.findings],
        reader(texts),
    )
    # A source used in several rows can repeat a finding word for word.
    unique = list(dict.fromkeys(findings))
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


def built_project(model: Model) -> BuiltProject:
    """Return the plain data of *model*, without findings."""
    project = model.project
    col = model.collected
    nodes = col.nodes
    worked = voltages(model)
    fed = worked.feeds
    guarded = protections(model)
    gauges, _ = point_gauges(model)
    points = [
        BuiltPoint(
            id=p.id,
            name=p.name,
            origin=p.origin,
            pins=tuple(model.id(n) for n in p.nodes if nodes[n].kind in ("pin", "terminal")),
            rails=tuple(_rail_id(nodes[n].id) for n in p.rails),
            wired=p.wired,
            anchor=p.anchor,
            as_names=p.as_names,
            supplies=tuple(sorted({f.name for f in fed.get(p.index, ())})),
            volts=point_voltage(fed.get(p.index, frozenset())),
            protection=tuple(sorted({g.rec.tag for g in guarded if p.index in g.points})),
            gauge=_gauge(gauges.get(p.index, [])),
        )
        for p in model.points
    ]
    drawn = [
        BuiltLoad(
            device=load.rec.tag,
            part=load.part,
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
            chain=None if w.chain is None else model.id(w.chain),
            drawn=None if w.drawn is None else (model.id(w.drawn.a), model.id(w.drawn.b)),
            id=wire_id,
            places=(drawing.places(a), drawing.places(b)),
        )
        for w, wire_id, asker, (a, b) in zip(
            model.wires, drawing.wire_ids, drawing.askers, model.places, strict=True
        )
    ]
    devices = []
    for rec in project.devices:
        on = {
            name: model.points[model.point_of[node]].id if node in model.point_of else None
            for name in rec.pins
            for node in (col.pin(rec, name),)
        }
        parts = tuple(
            BuiltPart(name, part.role, part.pin_names, _listed(part.symbol), part.address)
            for name, part in rec.parts.items()
        ) + tuple(_block_parts(rec))
        # A device whose listings are in error has no hosts.
        hosts = tuple(host.tag for host in rec.hosts) if id(rec) in col.fits else ()
        devices.append(
            BuiltDevice(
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
                values=tuple(rec.values),
                drawn_as=rec.drawn_as,
                sides=dict(rec.sides),
                sheet=drawing.block_sheet(rec),
                leads=dict(rec.leads),
                pinned=drawing.pins(rec),
                moves=dict(rec.moves),
                returns=lone_returns(rec.parts, rec.pins),
            )
        )
    rails = [
        BuiltRail(
            r.name,
            r.earth,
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
        BuiltTerminal(p.strip.tag, p.number, p.key, "derived" if p.new else "lock")
        for p in sorted(model.picks.all, key=lambda p: (p.strip.tag, name_order(str(p.number))))
    ]
    built = BuiltProject(
        project=project.name,
        file=project.file,
        numbering=project.numbering,
        points=points,
        wires=wires,
        bonds=[BuiltBond(model.points[b.other].id, model.points[b.earth].id) for b in model.bonds],
        links=[BuiltLink(link.device, link.pins, link.fitted) for link in model.links],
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
                g.currents,
                g.common,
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
                counted=tuple(t.counted),
                uncounted=t.uncounted,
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
        spares=model.spares,
        terminals=terminals,
        chains=[
            BuiltChain(
                model.id(c.hub),
                tuple(model.id(n) for n in c.path),
                "lock"
                if c.locked
                else "stale"
                # The lock keys a chain by the text of its screw.
                if model.text(c.hub) in model.stale_chains
                else "derived",
            )
            for c in model.chains
        ],
        sheets=drawing.sheets(),
        cables=built_cables(project.cables),
        strips=drawing.strips(),
    )
    return replace(built, wires=[*built.wires, *_bars(built)])


def _bars(built: BuiltProject) -> list[BuiltWire]:
    """Return the jumper bars of each bank of *built*, as wires of the kind "bar" (decisions #198).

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
            # A terminal's id holds the strip's tag and the marking, and not the bank. So when
            # another bank of the strip repeats a marking, a wire that ends on that other bank's
            # terminal ends on this bank's too, and the point is None when this bank's terminal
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


def _rail_id(made: NodeId) -> RailId | SupplyId:
    """Return *made*, the id of a rail or a supply node, as the type that says so."""
    match made:
        case RailId() | SupplyId():
            return made
        case _:
            raise AssertionError(f"{made!r} is no rail and no supply")


def _block_parts(rec: DeviceRec) -> list[BuiltPart]:
    """Return the parts that the blocks fitted to *rec* add, under the names that rows use on *rec*.

    Each pin has the name that it is shown with under the tag of *rec*. A
    block whose labels clash is shown under its own tag, so its pins are
    named `AUX1:53` there.
    """
    out = []
    for name, (owner, key) in rec.names.items():
        if owner is rec or owner.named_on is not rec:
            continue
        part = owner.parts[key]
        pins = part.pin_names
        if owner.shown_on is not rec:
            pins = tuple(f"{owner.tag}:{pin}" for pin in pins)
        out.append(BuiltPart(name, part.role, pins, _listed(part.symbol), part.address))
    return out


def _listed(symbol: str) -> str:
    """Return *symbol* when every symbol set lists it, and `BOX` otherwise.

    The check `symbol-unknown` reports the name that the device type writes.
    """
    return symbol if symbol in NAMES else BOX


def _gauge(entries: list[tuple[str, str]]) -> str | None:
    """Return the size that the lock entries of one point set, or None when they set none or differ."""
    sizes = {size for _, size in entries}
    return sizes.pop() if len(sizes) == 1 else None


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
        poles=found.poles,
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
