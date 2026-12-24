"""The check for a Reference part whose two pins have no voltage between them."""

from __future__ import annotations

from dataclasses import dataclass

from ferrule.checks._common import connection_at, joined, target_at
from ferrule.findings import Finding, Where, finding, site
from ferrule.parts import Reference
from ferrule.project import DeviceRec
from ferrule.resolve import Model
from ferrule.volts import Feed, across, point_voltage, tells, voltages


@dataclass
class _Wrong:
    """A reference pin of one device, and the first pins on one supply that it is not across."""

    rec: DeviceRec
    ref: str
    feeds: frozenset[Feed]
    where: Where
    marked: bool
    pins: list[str]


def reference_supply(model: Model) -> list[Finding]:
    """Report each reference pin that is not across a supply from the first pin of its part.

    The check starts when the first pin is on a point that has one stated
    voltage, and the build can tell a voltage from every feed of that point
    (`_measured()`). The check reports the reference pin when the build
    can't tell a voltage between the two pins. That covers a reference pin
    on the same supply point, on a point that the same supply reaches
    through a fuse or a contact, on another supply, or on an AC line next to
    a DC supply. It also covers a reference pin that `.spare()` marks. The check says
    nothing about which pin is +, because a sinking module and a sourcing
    module differ there. The `polarity` check does that for a part that
    states `plus=`. This check skips an unconnected reference pin, which the
    `unconnected-pin` check reports, and a pin that another finding covers.

    A reference pin gets one finding for all the first pins on one supply.
    First pins on different supplies give a finding each.
    """
    worked = voltages(model)
    col = model.collected
    wrong: dict[tuple[int, str, frozenset[Feed]], _Wrong] = {}
    for rec in model.project.devices:
        for part in rec.parts.values():
            if not isinstance(part, Reference):
                continue
            pin, ref = col.pin(rec, part.pin), col.pin(rec, part.ref)
            if {pin, ref} & model.unresolved:
                continue
            index = model.point_of.get(pin)
            feeds = worked.feeds.get(index) if index is not None else None
            if not feeds or not all(map(_measured, feeds)):
                continue
            # Contacts can feed the pin from outputs or lines of different voltages. One output
            # can have a voltage of its own to each of two others, and it is still one output.
            if point_voltage(feeds) is None and len({feed.node for feed in feeds}) > 1:
                continue
            if ref in model.point_of:
                if across(model, worked.feeds, rec, (part.pin, part.ref)):
                    continue
                where, marked = _ref_at(model, rec, ref), False
            elif ref in model.spared:
                decl = model.spared[ref]
                where, marked = decl.places.get(part.ref, (decl.where, ""))[0], True
            else:
                continue
            key = (ref, part.ref, feeds)
            entry = wrong.setdefault(key, _Wrong(rec, part.ref, feeds, where, marked, []))
            entry.pins.append(part.pin)
    return [_found(model, entry) for entry in wrong.values()]


def _measured(feed: Feed) -> bool:
    """Return whether the build can tell a voltage from *feed* to another point.

    It can for a supply output, and for a line of a `Rail.supply()` that
    `tells()` accepts.
    """
    return feed.pair is not None or (bool(feed.supply) and tells(feed))


def feeds_text(feeds: frozenset[Feed]) -> str:
    """Return the names of the rails and supplies in *feeds*, as a hint writes them."""
    names = sorted({feed.name for feed in feeds})
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def _ref_at(model: Model, rec: DeviceRec, ref: int) -> Where:
    """Return where the drawing puts *ref* on its point, or the device's declaration."""
    tied = ("mount", "jumper", "join")
    to_ref = [c for c in model.connections if ref in (c.a, c.b)]
    first = min(to_ref, key=lambda c: (c.kind in tied, c.order), default=None)
    if first is None:
        return rec.where
    return target_at(first.decl) if first.decl is not None else connection_at(first)


def _found(model: Model, wrong: _Wrong) -> Finding:
    """Return the finding for the reference pin and the first pins in *wrong*."""
    col = model.collected
    ref = model.text(col.pin(wrong.rec, wrong.ref))
    pins = joined([model.text(col.pin(wrong.rec, pin)) for pin in wrong.pins])
    verb = "is" if len(wrong.pins) == 1 else "are"
    supply = f"the supply that {pins} {verb} on"
    label = f"{ref} is not on the other side of {supply}"
    hint = f"connect {ref} to the other side of {feeds_text(wrong.feeds)}, {supply}"
    if wrong.marked:
        hint = f'remove "{wrong.ref}" from .spare(), and {hint}'
    return finding("reference-supply", site(wrong.where, label), hint=hint)
