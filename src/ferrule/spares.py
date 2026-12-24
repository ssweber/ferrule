"""Read what `.spare(..., note=...)` says about the conductors of a project.

A note is free text that says what to do with a spare conductor, such as
"cut" or "wrap, heat shrink". ferrule prints it and reads no meaning into
it. A conductor is a core of a `Cable`, a flying lead of a pre-made cable
such as a cordset, a core of a `FieldBox`, or a lead of a pigtail. A
`.spare()` on a sensor names a lead of its cordset when it names the
sensor's pin that the lead goes to.
"""

from __future__ import annotations

from ferrule.project import DeviceRec, RecordedProject, SpareDecl

# A pin of a device: the id of the device's record, and the pin's name.
Lead = tuple[int, str]


def lead_notes(project: RecordedProject) -> dict[Lead, tuple[str, SpareDecl]]:
    """Return the note of each flying lead that a `.spare()` gives one, and the call.

    When two calls give one lead a note, the first call counts. The check
    `spare_notes` reports the second call when its note differs.
    """
    found: dict[Lead, tuple[str, SpareDecl]] = {}
    for decl in project.spare_decls:
        if decl.note is None:
            continue
        for pin in decl.pins:
            lead = lead_of(decl.device, pin)
            if lead is not None:
                found.setdefault((id(lead[0]), lead[1]), (decl.note, decl))
    return found


def lead_of(rec: DeviceRec, pin: str) -> tuple[DeviceRec, str] | None:
    """Return the flying lead that pin *pin* of *rec* is or goes to, or None when there is none."""
    seen = {id(rec)}
    while pin not in rec.loose:
        seat = rec.seats.get(pin)
        if seat is None or id(seat[0]) in seen:
            return None
        rec, pin = seat
        seen.add(id(rec))
    return rec, pin
