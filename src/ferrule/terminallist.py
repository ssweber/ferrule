"""The terminal list: each terminal of each strip, with the wires that land on it.

`landed()` reads the terminals of one strip from the build. The terminal list
and the table of a strip on a page (`ferrule.striptable`) both print what it
returns.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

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
    end, and the terminals that jumper bars and combs join it to, such as
    "to TB4:3". The first row of a terminal names them, and its other rows
    leave them out.
    The bars of a bank join each of its terminals to the next one, across
    the whole bank, as the BOM orders them. So a spare terminal of a bank
    names its bars too. A comb joins the last terminal of a bank to the
    first one of the next bank.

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
    for strip in sorted(built.strips, key=lambda s: name_order(s.tag)):
        found = landed(strip, ends)
        for each in found:
            joined = sorted({*each.bars, *each.combs}, key=end_order)
            jumper = f"to {', '.join(map(str, joined))}" if joined else ""
            wires = [(number, str(far)) for far, number in each.wires]
            rows += [
                (strip.tag, strip.location, each.marking, number, far, "" if i else jumper)
                for i, (number, far) in enumerate(wires or [("", "spare" if each.spare else "")])
            ]
        if not found:
            rows.append((strip.tag, strip.location, "", "", "", ""))
    return rows


@dataclass(frozen=True)
class Landed:
    """One terminal of a strip, with what lands on it.

    `node` is a terminal, or a bank that has no terminal left for a wire.
    `marking` is the text on the terminal, or the name of the bank. `wires`
    holds the far end and the number of each wire, in the order of the far
    ends. A wire with no number has "". `bars` holds the ends that a jumper bar
    joins to the terminal, and `combs` those that a comb joins to it. `spare`
    is True when no wire lands on the terminal and no pin in use is mounted on it.
    """

    node: NodeId
    marking: str
    wires: tuple[tuple[NodeId, str], ...]
    bars: tuple[NodeId, ...]
    combs: tuple[NodeId, ...]
    spare: bool


def landed(strip: BuiltStrip, ends: Ends) -> list[Landed]:
    """Return each terminal of *strip* in the strip's order, then each full bank that a wire ends at.

    Terminals that share a marking are one entry (`terminal_list`).
    """
    spares = set(ends.built.spares)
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
    banked, combed = _bank_neighbors(strip)
    found: list[Landed] = []
    for node in [*listed, *whole]:
        at = ends.wires_at(node)
        # The bars of a bank cover all of its terminals, spares too, as the BOM orders them.
        # A bar wire counts only when it runs into a full bank's own end, such as TB:A, which
        # the strip does not hold.
        barred = {other_end(w, node) for w in at if w.kind == "bar"}
        through = {far for far in barred if node not in listed or far not in listed}
        wires = sorted(
            ((other_end(w, node), w.number or "") for w in at if w.kind != "bar"),
            key=lambda t: (end_order(t[0]), t[1]),
        )
        # A plug straight on the terminal, such as a sensor's in a field box, ties it too.
        tied = ends.tied(node) or ends.ties.get(node, [])
        # It is spare when each pin on it is. The second of two parallel leads can be spare
        # on the terminal that a sensor's BU sits on, and that terminal is no spare.
        spare = not wires and (node in spares or all(pin in spares for pin in tied))
        found.append(
            Landed(
                node,
                ends.end(node).rest,
                tuple(wires),
                tuple(sorted(banked.get(node, set()) | through, key=end_order)),
                tuple(sorted(combed.get(node, set()), key=end_order)),
                spare,
            )
        )
    return found


def _bank_neighbors(
    strip: BuiltStrip,
) -> tuple[dict[NodeId, set[NodeId]], dict[NodeId, set[NodeId]]]:
    """Return the terminals that jumper bars join to each terminal of a bank of *strip*, and those that combs do.

    The bars join each terminal of a bank to the next one in the strip's
    list, across the whole bank. A bank with one terminal has no bar. A comb
    joins the last terminal of a bank to the first one of the next. The
    keys and the values are terminal ids, such as TB5:2. Terminals that
    share a marking share an id, so a terminal of `[3] * 4` is joined to
    TB:3.
    """
    barred: dict[NodeId, set[NodeId]] = {}
    combed: dict[NodeId, set[NodeId]] = {}
    members: dict[str, list[TerminalId]] = {}
    for terminal in strip.terminals:
        if terminal.bank is not None:
            members.setdefault(terminal.bank, []).append(TerminalId(strip.tag, terminal.marking))
    bars = [pair for ids in members.values() for pair in pairwise(ids)]
    combs = [(members[a][-1], members[b][0]) for a, b in strip.combs]
    for joined, pairs in ((barred, bars), (combed, combs)):
        for left, right in pairs:
            joined.setdefault(left, set()).add(right)
            joined.setdefault(right, set()).add(left)
    return barred, combed


def terminal_list_csv(built: BuiltProject) -> str:
    """Return the terminal list of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, terminal_list(built))
