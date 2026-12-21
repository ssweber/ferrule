"""The terminal list: each terminal of each strip, with the wires that land on it."""

from __future__ import annotations

from ferrule.built import BuiltProject, BuiltStrip
from ferrule.ends import Ends, end_order, other_end
from ferrule.ids import NodeId, TerminalId
from ferrule.project import name_order
from ferrule.tables import csv_text

COLUMNS = ("Strip", "Location", "Terminal", "Wire", "Far end", "Jumper")

Row = tuple[str, str, str, str, str, str]


def terminal_list(built: BuiltProject) -> list[Row]:
    """Return a row for each wire on each terminal of *built*.

    The strips come in the order of their tags, and the terminals of a
    strip in the strip's order. The wires on one terminal come in the order
    of their far ends. A row holds the strip's tag, its
    location, the terminal's marking, the wire's number, the wire's other
    end, and the jumper bars on the terminal, such as "to TB4:3". The first
    row of a terminal names its bars, and its other rows leave them out.
    The bars of a bank join each of its terminals to the next one, across
    the whole bank, as the BOM orders them. So a spare terminal of a bank
    names its bars too.

    A terminal with no wire has one row, with "spare" for its far end.
    A terminal that mounting ties to a pin, such as a terminal of a
    ZIPLink module or a port of a field box, carries that pin. With no
    wire, it is spare only when each such pin is, and its far end is empty
    otherwise.
    Terminals of a bank that share a marking, such as `[3] * 4`, are listed
    as one terminal with all their wires, because the build does not say
    which of them a wire is on. When a bank has no terminal left for a
    wire, the wire's end is the bank, such as TB2:P. Its rows come after
    the strip's terminals, with the bank's name for the terminal. A strip whose
    declaration lists no terminals, and that no wire reaches, has one row
    with "" for the terminal.
    """
    ends = Ends(built)
    rows: list[Row] = []
    spares = set(built.spares)
    for strip in sorted(built.strips, key=lambda s: name_order(s.tag)):
        rows += _strip_rows(strip, ends, spares)
    return rows


def _strip_rows(strip: BuiltStrip, ends: Ends, spares: set[NodeId]) -> list[Row]:
    listed: list[NodeId] = list(
        dict.fromkeys(TerminalId(strip.tag, t.marking) for t in strip.terminals)
    )
    # The ends on the strip that are not a terminal of its list: a full bank.
    whole = sorted(
        {
            node
            for wire in ends.built.wires
            for node in (wire.start, wire.end)
            if node not in listed and ends.end(node).tag == strip.tag
        },
        key=end_order,
    )
    banked = _bank_neighbors(strip)
    rows: list[Row] = []
    for node in [*listed, *whole]:
        terminal = ends.end(node).rest
        at = ends.wires_at(node)
        # The bars of a bank cover all of its terminals, spares too, as the BOM orders them.
        # A bar wire counts only when it runs into a full bank's own end, such as TB:A, which
        # the strip does not hold.
        barred = {other_end(w, node) for w in at if w.kind == "bar"}
        through = {far for far in barred if node not in listed or far not in listed}
        bars = sorted(banked.get(node, set()) | through, key=end_order)
        jumper = f"to {', '.join(str(bar) for bar in bars)}" if bars else ""
        landed = sorted(
            ((other_end(w, node), w.number or "") for w in at if w.kind != "bar"),
            key=lambda t: (end_order(t[0]), t[1]),
        )
        rows += [
            (strip.tag, strip.location, terminal, number, str(far), "" if i else jumper)
            for i, (far, number) in enumerate(landed)
        ]
        if not landed:
            # A plug straight on the terminal, such as a sensor's in a field box, ties it too.
            tied = ends.tied(node) or ends.ties.get(node, [])
            # It is spare when each pin on it is. The second of two parallel leads can be spare
            # on the terminal that a sensor's BU sits on, and that terminal is no spare.
            spare = node in spares or all(pin in spares for pin in tied)
            far = "spare" if spare else ""
            rows.append((strip.tag, strip.location, terminal, "", far, jumper))
    if not rows:
        rows.append((strip.tag, strip.location, "", "", "", ""))
    return rows


def _bank_neighbors(strip: BuiltStrip) -> dict[NodeId, set[NodeId]]:
    """Return the terminals that jumper bars join to each terminal of a bank of *strip*.

    The bars join each terminal of a bank to the next one in the strip's
    list, across the whole bank. A bank with one terminal has no bar. The
    keys and the values are terminal ids, such as TB5:2. Terminals that
    share a marking share an id, so a terminal of `[3] * 4` is joined to
    TB:3.
    """
    joined: dict[NodeId, set[NodeId]] = {}
    members: dict[str, list[TerminalId]] = {}
    for terminal in strip.terminals:
        if terminal.bank is not None:
            members.setdefault(terminal.bank, []).append(TerminalId(strip.tag, terminal.marking))
    for ids in members.values():
        for left, right in zip(ids, ids[1:], strict=False):
            joined.setdefault(left, set()).add(right)
            joined.setdefault(right, set()).add(left)
    return joined


def terminal_list_csv(built: BuiltProject) -> str:
    """Return the terminal list of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, terminal_list(built))
