"""Text that several checks write: how to name a point, a source or a `.pin()` target."""

from __future__ import annotations

from ferrule.declare import Rail
from ferrule.findings import Finding, Level, Where
from ferrule.project import Element, PinDecl, Point
from ferrule.resolve import Model


def finding(code: str, where: Where, message: str, fix: str, level: Level = "error") -> Finding:
    """Return a finding with *code* at *where*."""
    return Finding(code, level, where, message, fix)


def target_text(decl: PinDecl) -> str:
    """Return the point that *decl* names, as the drawing file writes it."""
    target = decl.target
    if isinstance(target, Rail):
        return target.name
    if isinstance(target, Element):
        return target.labels[0] if target.labels else (target.written or target.text)
    if isinstance(target, Point):
        return target.name or "the named point"
    return "its point"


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


def joined(texts: list[str]) -> str:
    """Return *texts* as an English list: "A", "A and B", "A, B and C"."""
    if len(texts) < 2:
        return "".join(texts)
    return ", ".join(texts[:-1]) + " and " + texts[-1]
