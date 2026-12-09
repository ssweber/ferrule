"""What several checks need: where a connection is written, how to name a point or source, and how to judge a load against a rating."""

from __future__ import annotations

import math
import re

from ferrule.connect import Connection
from ferrule.declare import Rail
from ferrule.findings import Frame, Level, Where, site
from ferrule.project import Element, PinDecl, Point, Switched
from ferrule.quantities import Value
from ferrule.resolve import Model, ModelPoint


def connection_at(connection: Connection) -> Where:
    """Return where the drawing file writes *connection*: a `.pin()`'s point, or the row's part."""
    decl = connection.decl
    if decl is not None and connection.kind in ("pin", "feed") and decl.target_at is not None:
        return decl.target_at
    return connection.where


def target_at(decl: PinDecl) -> Where:
    """Return where *decl* writes its point, or the `.pin()` call when that is not known."""
    return decl.target_at or decl.where


def what_at(decl: PinDecl) -> Where:
    """Return where *decl* writes its pins, or the `.pin()` call when that is not known."""
    return decl.what_at or decl.where


def target_text(decl: PinDecl) -> str:
    """Return the point that *decl* names, as the drawing file writes it.

    For an odd return, that is the point after the contacts (decisions #166).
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
    """Say whether *point* joins sources that may not be joined.

    The minus outputs of DC supplies may be one point.
    """
    nodes = model.collected.nodes
    return len(point.sources) > 1 and not all(nodes[n].minus for n in point.sources)


def source_text(model: Model, node: int) -> str:
    """Return a source as a reader knows it: a rail's name, or a pin with its supply name."""
    nodes = model.collected.nodes
    item = nodes[node]
    if item.kind != "pin":
        return item.text
    label = next((n.text for n in nodes if n.supply_of == node), None)
    return f"{label} ({item.text})" if label else item.text


def bond_text(model: Model, node: int) -> str:
    """Return the name of a bonded source: a rail's or supply's name, else the pin."""
    nodes = model.collected.nodes
    item = nodes[node]
    if item.kind != "pin":
        return item.text
    return next((n.text for n in nodes if n.supply_of == node), item.text)


def name_order(text: str) -> tuple[list[int | str], str]:
    """Return a sort key for a name in a message, with the numbers in it in order: TB:9, TB:10.

    Messages sort names with it, so that they do not follow the declarations.
    """
    parts = re.split(r"(\d+)", text)
    # Two names can have equal parts, such as TB:1 and TB:01.
    return [int(t) if t.isdecimal() else t for t in parts], text


def joined(texts: list[str]) -> str:
    """Return *texts* as an English list: "A", "A and B", "A, B and C"."""
    if len(texts) < 2:
        return "".join(texts)
    return ", ".join(texts[:-1]) + " and " + texts[-1]


MARGIN = 0.8
"""Above this share of a rating is a warning. A part sized at 1.25 times its load carries 80 %."""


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


def share_text(amps: float, rating: float) -> str:
    """Return *amps* as a whole percentage of *rating*: "90%"."""
    return f"{round(100 * amps / rating):g}%"


def rating_at(rating: Value, label: str) -> Frame:
    """Return a frame at *rating*'s keyword, such as `amps=`, labelled *label*."""
    token = f"{rating.keyword}=" if rating.keyword is not None else ""
    return site(Where(rating.file, rating.line), label, token)
