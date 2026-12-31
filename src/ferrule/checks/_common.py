"""What several checks need: where a connection is written, how to name a point or source, and how to judge a load against a rating."""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence, Set
from typing import Literal, assert_never

from ferrule.capacity import Current, LeftOut
from ferrule.circuit import Circuit
from ferrule.collected import Connection
from ferrule.currents import STAR, WINDING, Doubt
from ferrule.declare import Rail
from ferrule.feeders import may_share
from ferrule.findings import Frame, Level, Where, site
from ferrule.hints import Hint, Words, spread
from ferrule.ids import PinId
from ferrule.lock import lock_path, unlock_command
from ferrule.model import Model, ModelPoint
from ferrule.movers import throw_of, trips
from ferrule.parts import Contact
from ferrule.project import (
    ContactSide,
    DeviceRec,
    Element,
    PinDecl,
    Point,
    Switched,
    name_order,
    py_name,
)
from ferrule.quantities import Value
from ferrule.volts import LoadVolts, Pair, voltages


def connection_at(connection: Connection) -> Where:
    """Return where the drawing file writes *connection*: a `.pin()`'s point, or the row's part."""
    decl = connection.decl
    if decl is not None and connection.kind in ("pin", "feed") and decl.target_at is not None:
        return decl.target_at
    return connection.where


def earthed(model: Model) -> set[int]:
    """Return the index of each point that an earth rail reaches, through any contacts."""
    earth = model.collected.earth
    rails = [point.index for point in model.points if not earth.isdisjoint(point.nodes)]
    return set(Circuit.of(model).flood(dict.fromkeys(rails, frozenset({"earth"}))))


def delete_entry(model: Model, table: str, key: PinId | str) -> str:
    """Return how to delete the entry *key* of *table* from the lock, as a hint says it.

    The hint gives the command where it can. The command reads the lock
    beside the drawing, so it is no help when a script gave the build another
    lock.
    """
    file, path = model.project.file or "", model.lock.path
    command = unlock_command(file, table, str(key))
    if command is None or path is None or path.resolve() != lock_path(file):
        return f'delete the entry "{key}"'
    return f"delete the entry with {command}"


def target_at(decl: PinDecl) -> Where:
    """Return where *decl* writes its point, or the `.pin()` call when that is not known."""
    return decl.target_at or decl.where


def what_at(decl: PinDecl) -> Where:
    """Return where *decl* writes its pins, or the `.pin()` call when that is not known."""
    return decl.what_at or decl.where


def target_text(decl: PinDecl) -> str:
    """Return the point that *decl* names, as the drawing file writes it.

    For an odd return, that is the point after the contacts.
    """
    target = decl.target
    if isinstance(target, Switched):
        target = target.end
    if isinstance(target, Rail):
        return target.name
    if isinstance(target, Element):
        return target.labels[0] if target.labels else (target.written or target.text)
    if isinstance(target, Point):
        return target.name or "the named point"
    return "its point"


def shorted(model: Model, point: ModelPoint) -> bool:
    """Say whether *point* joins sources that may not be joined (`may_share`)."""
    nodes = model.collected.nodes
    return not may_share(nodes[n] for n in point.sources)


def sources_at(model: Model, node: int) -> frozenset[int]:
    """Return the sources that *node* is connected to, with itself. An earth rail is one."""
    at = model.point_of.get(node)
    if at is None:
        return frozenset({node} if model.collected.nodes[node].source else ())
    return frozenset(model.points[at].sources)


def source_text(model: Model, node: int) -> str:
    """Return a source as a reader knows it: a rail's name, or a pin with its supply name."""
    nodes = model.collected.nodes
    item = nodes[node]
    if item.kind != "pin":
        return item.text
    label = next((n.text for n in nodes if n.supply_of == node), None)
    return f"{label} ({item.text})" if label else item.text


def contacts_like(host: DeviceRec, sides: Set[tuple[DeviceRec, str, bool]]) -> list[ContactSide]:
    """Return each contact of *host* that is closed together with one of *sides*, those included.

    Each of *sides* is a device, a part of it, and whether it is the NC side.
    Only the contacts that a type's `contact_list` lists count, and those of
    a selector switch, which state the positions that close them. The type can
    be that of a block on *host*, such as a timer block. Contacts that a type
    declares one by one, such as those of a drive, can mean different things.
    """

    def known(rec: DeviceRec, name: str) -> bool:
        part, family = rec.parts[name], rec.named_part(name)[1].split("[")[0]
        listed = family in host.contacts or (
            rec.parts_on_host and name.split("[")[0] in rec.contacts
        )
        return isinstance(part, Contact) and (listed or part.turn is not None)

    throws = {throw_of(*side) for side in sides if known(*side[:2])}
    return [
        side
        for side in host.contacts_in(None)
        if known(side.owner, side.part) and throw_of(side.owner, side.part, side.nc) in throws
    ]


def contact_use(model: Model, side: ContactSide) -> Literal["used", "spare", "free"]:
    """Say whether a wire reaches *side*, `.spare()` names it, or neither.

    The wires of a relay in a socket are on the screws of the socket.
    """
    pin, names = model.collected.pin, [each.name for pole in side.poles for each in pole]
    screws = {pin(*side.owner.screw(name)) for name in names}
    if screws & model.wired:
        return "used"
    pins = screws | {pin(side.owner, name) for name in names}
    return "spare" if pins & model.spared.keys() else "free"


def bond_text(model: Model, node: int) -> str:
    """Return the name of a bonded source: a rail's or supply's name, else the pin."""
    nodes = model.collected.nodes
    item = nodes[node]
    if item.kind != "pin":
        return item.text
    return next((n.text for n in nodes if n.supply_of == node), item.text)


def carried_text(current: Current) -> str:
    """Return what an output carries, such as "carries 0.4 A to SV1".

    It is "may carry" when the sum is `doubtful`.
    """
    amps, loads = amps_text(current.amps), joined([load.text for load in current.counted])
    if not current.returns:
        return f"carries {amps} to {loads}"
    return f"{'may carry' if current.doubtful else 'carries'} {amps} for {loads}"


def joined(texts: list[str]) -> str:
    """Return *texts* as an English list: "A", "A and B", "A, B and C"."""
    if len(texts) < 2:
        return "".join(texts)
    return ", ".join(texts[:-1]) + " and " + texts[-1]


def soft_starter_hint(model: Model, pins: Collection[int]) -> str:
    """Return the end of a hint, for poles that can be those of a soft starter.

    A user's own class of a soft starter looks like an overload when its
    poles move a fault contact and it doesn't say what it is. An overload
    has no control supply, so the hint is only for a device with one. *pins*
    are pins of the poles. The text is empty when there is no such device.
    """
    nodes = [model.collected.nodes[n] for n in pins]
    recs = {
        node.device.tag: node.device
        for node in nodes
        if node.device is not None
        and not (node.device.contactor or node.device.soft_starter)
        and any(part.role == "Load" for part in node.device.parts.values())
        and any(
            trips(node.device, name) and node.pin in part.pin_names
            for name, part in node.device.parts.items()
        )
    }
    texts = [
        f". If {tag} is a soft starter, write `soft_starter = True` in the class {rec.type}"
        for tag, rec in sorted(recs.items())
    ]
    return "".join(texts)


def pair_text(model: Model, pair: Pair) -> str:
    """Return the name of a supply output pair: "T1", or "T1's output x1/x0" when T1 has several."""
    tag = py_name(pair.rec.tag)
    if sum(x.rec is pair.rec for x in voltages(model).pairs.values()) == 1:
        return tag
    return f"{tag}'s output {pair.parts[0]}/{pair.parts[1]}"


def left_texts(left: Collection[LeftOut], effect: str = "") -> list[str]:
    """Return the text for each reason in *left*, with the loads that a total leaves out for it.

    *effect* says what the missing loads change, such as "the total can be
    higher". Each text ends with it, unless it is empty.
    """
    by_reason: dict[str, list[str]] = {}
    for x in sorted((x for x in left if x.why != "apart"), key=lambda x: name_order(x.text)):
        by_reason.setdefault(x.reason, []).append(x.name if x.load is None else x.load.text)
    none = {x.reason for x in left if x.why == "no draw"}
    said = []
    for reason, names in by_reason.items():
        if reason in none:
            state = "states" if len(names) == 1 else "state"
            so = f", so {effect}" if effect else ""
            said.append(f"{joined(names)} {state} no draw{so}.")
        else:
            so = f" So {effect}." if effect else ""
            said.append(f"The build did not count {joined(names)}: {reason}.{so}")
    return said


MARGIN = 0.8
"""Above this share of a rating is a warning. A part sized at 1.25 times its load carries 80 %.

For a power supply, a tip by Wöhrle on DigiKey's TechForum keeps about 20 %
in reserve for loads that somebody adds later:
https://forum.digikey.com/t/tech-tip-how-to-size-a-24-v-din-rail-power-supply-reserve-temperature-and-mounting/73202
A 2018 white paper by Advantech rates the supply 30 % above its load, so the
load is about 77 % of the rating:
https://www.advantech.com/resources/white-papers/14e50967-8023-4b48-9fb4-81e6947e0580
Some people size a supply at twice its load. The build gives no warning
between 50 % and 80 %, and that is on purpose.
"""


def load_level(amps: float, rating: float) -> Level | None:
    """Return "error" over *rating*, "warning" above 80 % of it, and None otherwise.

    A sum such as 6 × 0.1 A may differ from 0.6 A in its last bit, so a
    current that is close to a bound counts as on it.
    """
    if amps > rating and not math.isclose(amps, rating):
        return "error"
    if amps > MARGIN * rating and not math.isclose(amps, MARGIN * rating):
        return "warning"
    return None


def amps_text(amps: float, unit: str = "A") -> str:
    """Return *amps* as a message writes it, to four places at most: "0.15 A"."""
    return f"{round(amps, 4):g} {unit}"


def share_note(tag: str, motor: str, part: float, amps: float | None = None) -> str:
    """Return the sentence that says why *tag* is sized for *part* of the current of *motor*.

    *part* is what `motors.share()` returns, and not 1. *amps* is the
    current of the motor, or None when the build knows none. With it, the
    sentence gives the part in amps too.
    """
    of = "the motor's current" if amps is None else f"the motor's {amps_text(amps)}"
    carries = "" if amps is None else f"{amps_text(amps * part)}, "
    if part == STAR:
        return (
            f"{tag} joins the windings of {motor} in a star. A start in star draws a third of the "
            "current of a start in delta (ABB 1SBC009500R1002, page 1/5). So the build counts "
            f"{carries}a third of {of}. That suits a motor that starts with little or no load."
        )
    return (
        f"In delta, each pole of {tag} feeds one winding of {motor}, "
        f"which carries {carries}{share_text(part, 1)} of {of}."
    )


def at_least(value: float) -> str:
    """Return *value* to four digits, rounded up, so that a part rated at the number is enough."""
    step = 10.0 ** (math.floor(math.log10(value)) - 3)
    steps = value / step
    whole = round(steps) if math.isclose(steps, round(steps)) else math.ceil(steps)
    return f"{whole * step:g}"


def share_text(amps: float, rating: float) -> str:
    """Return *amps* as a whole percentage of *rating*: "90%"."""
    return f"{round(100 * amps / rating):g}%"


def doubt_text(doubt: Doubt, doubtful: Sequence[LoadVolts]) -> Hint:
    """Return the sentence that says why the current of the loads *doubtful* is unsure."""
    loads = spread([x.code for x in doubtful], last=" and ")
    match doubt:
        case "no supply":
            return Hint(
                "the build finds no supply across ",
                loads,
                ". It follows no supply through another load",
            )
        case "other supply":
            return Hint(loads, " can also get power another way")
        case "unknown angles":
            return Hint(
                "the build can't tell the angles between the currents of ",
                loads,
                ", so it adds them in full",
            )
        case "voltages":
            return Hint(
                loads,
                " gets several voltages, so the build can't tell the current in each of its leads",
            )
        case "angles":
            them = "both" if len(doubtful) == 2 else "all of them"
            return Hint(
                "the currents of ",
                loads,
                f" are not in phase, and the build assumes one power factor for {them}",
            )
        case "together" if len(doubtful) == 1:
            return Hint(
                "the build finds no state of the contacts in which all of the current of ",
                loads,
                " surely flows here",
            )
        case "together":
            return Hint("the build can't tell whether ", loads, " are on at the same time")
        case "contacts":
            return unsettled_text([x.code for x in doubtful])
        case other:
            assert_never(other)


def unsettled_text(motors: Sequence[Words]) -> Hint:
    """Return the sentence that says why the build counts the whole of *motors*, which may be in delta."""
    their, each = ("its", "the motor") if len(motors) == 1 else ("their", "each motor")
    return Hint(
        "so many contactors, relays and switches are wired together around ",
        spread(motors, last=" and "),
        f" that the build did not work out whether {their} windings are in delta. It counts the "
        f"whole current of {each}. In delta, a pole that feeds one winding carries "
        f"{share_text(WINDING, 1)} of that",
    )


def by_hand(reason: Hint, fix: str, never: str) -> Hint:
    """Return the hint for a current that is unsure for *reason*.

    *never* names the part and what it does, such as "F1 never carries".
    """
    return Hint(
        reason,
        f". Check the current by hand. If it is too high, {fix}. "
        f"If {never} that much, leave it as it is",
    )


def rating_at(rating: Value, label: str) -> Frame:
    """Return a frame at *rating*'s keyword, such as `amps=`, labeled *label*."""
    token = f"{rating.keyword}=" if rating.keyword is not None else ""
    return site(Where(rating.file, rating.line), label, token)
