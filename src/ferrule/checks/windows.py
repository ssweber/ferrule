"""The checks on the windows of sensors: one with no wire, and a jumper through one."""

from __future__ import annotations

from ferrule.checks.pins import _checked
from ferrule.findings import Finding, finding, site
from ferrule.hints import Code, Hint, New
from ferrule.ids import BankId, TerminalId
from ferrule.parts import Window
from ferrule.resolve import Model


def unconnected_windows(model: Model) -> list[Finding]:
    """Report each window that no row names, and each place in a row where no wire passes through one.

    The window of a sensor with a bare `.spare()` may be empty. A device
    that has a finding is not reported again. An `Or` of named points starts
    new lines, so a sensor before it has no wire. Any mistake can keep a wire
    from a row, so the check looks at such places once the file has no error.
    """
    project, windows = model.project, model.collected.windows
    named = {(id(el.device), el.part) for el in windows}
    spare = {id(d.device) for d in project.spare_decls if not d.what}
    left_out = project.left_out
    reported = {id(rec) for rec in [*project.named, *left_out.devices, *left_out.entries]}
    found = [
        finding(
            "unconnected-window",
            site(rec.where, f"no line passes through {rec.part_text(name)}"),
            hint=Hint(
                "name it in the wire() header of the row whose line it measures: ",
                Code("with power(", New("L1"), "), wire(", rec.part_code(name), "): ..."),
            ),
        )
        for rec in project.devices
        if _checked(model, rec) and id(rec) not in spare | reported
        for name, part in rec.parts.items()
        if isinstance(part, Window) and (id(rec), name) not in named
    ]
    if any(f.level == "error" for f in [*project.findings, *model.collected.findings]):
        return found
    wired = {id(el) for c, _ in model.wire_of for el in c.windows}
    return found + [
        finding(
            "unconnected-window",
            site(el.where, "no wire of the row passes through this window"),
            hint=Hint(
                "name it between two places that a wire of the row joins. An Or of named points "
                "starts lines of its own, so name the sensor after it: ",
                Code("wire(Or(", New("A"), ", ", New("B"), "), ", el.words, ")"),
            ),
        )
        for el in windows
        if id(el) not in wired
    ]


def window_jumper(model: Model) -> list[Finding]:
    """Report each window that a jumper of one strip passes through, because no row draws a jumper."""
    found: dict[int, Finding] = {}
    for c, _ in model.wire_of:
        a, b = (model.collected.nodes[end].id for end in (c.a, c.b))
        if not isinstance(a, TerminalId | BankId) or not isinstance(b, TerminalId | BankId):
            continue
        for el in c.windows if a.tag == b.tag else ():
            found.setdefault(
                id(el),
                finding(
                    "window-jumper",
                    site(el.where, f"the jumper from {a} to {b} passes through this window"),
                    hint=Hint(
                        "end the row on a terminal of another strip, or name the sensor in the "
                        "row that runs to the load: ",
                        Code("with wire(", el.words, "): load(", New("M1"), ")"),
                    ),
                ),
            )
    return list(found.values())
