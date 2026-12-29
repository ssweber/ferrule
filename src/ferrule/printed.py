"""The text that `print()` shows for a device or a strip.

    C1  Contactor
      coil    A1-A2                          load(C1)
      poles   1L1-2T1, 3L2-4T2, 5L3-6T3      wire(C1)
      aux[1]  13-14                      NO  C1.aux[1]
      aux[2]  21-22                      NC  C1.aux[2].nc

The first line has the tag and the type. Each other line has the name of a
part, the pins that the device prints, what the part is, and the code that
names it in the drawing file. The code of a load, an input, a source or a set
of poles includes the verb of the row. The code of a contact is its name alone.
A changeover contact has a line for each side. The pins that no part has come last, each with its
name in brackets, such as `PWS1["NC1"]`. The only earth pin of a device has its name in a row,
`M1.earth`.

The first line has the tag because the drawing prints it. The code has the name
that is bound to the device where the file prints it, such as `pump` for
`pump = Motor("MTR1")` (`name_in`). With no such name the code has the tag. A
device whose tag is no Python name, or is the name of something else in the
file, has no code.

A module that names its relays shows each part under the name of its relay:

    R5-8  RS4N_DE
      R5.coil  5-1       load(R5)
      R5.ch    13-9  NO  R5

A strip has a line for each bank, for the terminals in the bank, and for each
separate terminal. Three or more terminals whose markings count up share one
line.

Nothing here records. The functions read the record of the device and never
look a part up as a row does, because that can report a finding.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable, Mapping, Sequence

from ferrule.context import user_frame
from ferrule.device import Device, ScrewRef, default_part, relay_part, spoiled
from ferrule.hints import Code, Names, is_name
from ferrule.parts import Contact, Load, Part, Pin, Terminal, Through
from ferrule.project import ContactSide, DeviceRec, Relay, Verb, family_of
from ferrule.relays import RelayRef
from ferrule.strips import Strip

Line = tuple[str, str, str, str]
"""The name of a part, its pins, what it is, and the code that names it."""

# The verb of a row that takes a part of each role. A `Cable` names a port.
_VERBS: dict[str, Verb] = {
    "Load": "load",
    "Transform": "load",
    "Input": "sense",
    "Through": "wire",
    "Window": "wire",
    "Source": "power",
}


def name_in(names: Mapping[str, object], rec: DeviceRec) -> str | None:
    """Return the first of *names* that is bound to the device or the strip of *rec*, or None.

    *names* is a namespace, such as `globals()` of a drawing file. A name
    that starts with `_` doesn't count, because a notebook binds `_` to the
    last value it showed. The variable of a loop counts while the loop runs.
    """
    for name, value in names.items():
        # A device that a finding left out has no record.
        if isinstance(value, Device | Strip) and vars(value).get("_rec") is rec:
            if is_name(name) and not name.startswith("_"):
                return name
    return None


def _names_here() -> Mapping[str, object]:
    """Return the global names of the file whose statement is running.

    A row stands outside every function. So a function that prints, such as
    a helper or `logging`, passes the names of the file that called it.
    """
    frame = user_frame()
    while frame is not None and frame.f_code.co_flags & inspect.CO_OPTIMIZED:
        frame = frame.f_back
    return {} if frame is None else frame.f_globals


def device_text(device: Device) -> str:
    """Return the parts and the pins of *device*, one on each line."""
    kind = type(device).__name__
    if "_rec" not in vars(device):
        return _bare_head(device, device.tag)
    rec = device._rec
    if rec.lender is not None:
        head = rec.called
    else:
        head = f"{rec.tag}  {kind}" if rec.tagged else f"{kind} with no tag"
    if rec.tagged and rec.named_on is not None:
        head += f" on {rec.named_on.tag}"
    names = _names_here()
    return _table(head, [*_part_lines(names, rec), *_pin_lines(names, device)])


def strip_text(strip: Strip) -> str:
    """Return the groups and the terminals of *strip*, with a run of terminals on one line."""
    if "_rec" not in vars(strip):
        return _bare_head(strip, vars(strip).get("tag"))
    return _table(f"{strip.tag}  {type(strip).__name__}", _terminal_lines(_names_here(), strip))


def _bare_head(owner: Device | Strip, tag: object) -> str:
    """Return the text of a device or a strip that has no record, so no parts to list.

    A finding left it out, or its class prints it before the declaration is recorded.
    """
    kind = type(owner).__name__
    return (f"{tag}  {kind}" if isinstance(tag, str) else kind) + (
        "\n  left out of the drawing, because a finding reports it" if spoiled(owner) else ""
    )


def _table(head: str, lines: Sequence[Line]) -> str:
    """Return *head* and *lines* under it, with each column as wide as its widest text."""
    widths = [max(map(len, column)) for column in zip(*lines, strict=True)]
    rows = (
        "  ".join(text.ljust(width) for text, width in zip(line, widths, strict=True) if width)
        for line in lines
    )
    return "\n".join([head, *(f"  {row}".rstrip() for row in rows)])


# ── devices ─────────────────────────────────────────────────────────────


def _parts(rec: DeviceRec) -> list[tuple[str, DeviceRec, str]]:
    """Return each part that rows can name on *rec*: its name, its device and its name there.

    The parts of the blocks on *rec* count too. No row names a Reference part.
    """
    named = rec.names or {name: (rec, name) for name in rec.parts}
    return [
        (name, owner, key)
        for name, (owner, key) in named.items()
        if owner.parts[key].role != "Reference"
    ]


def _part_lines(names: Mapping[str, object], rec: DeviceRec) -> list[Line]:
    """Return a line for each part, with the parts of the blocks on *rec*."""
    out: list[Line] = []
    for name, owner, key in _parts(rec):
        part = owner.parts[key]
        if isinstance(part, Contact):
            sides = [side for side in rec.contacts_in(family_of(name)) if side.name == name]
            out += _contact_lines(names, sides)
            continue
        verb = _VERBS.get(part.role)
        code = _code(names, owner, key, owner.part_code(key), verb)
        if verb and code:
            code = f"{verb}({code})"
        what = "" if verb else part.role.lower()
        out.append((_shown_name(owner, key), _pins(part, owner.number), what, code))
    return out


def _contact_lines(names: Mapping[str, object], sides: Sequence[ContactSide]) -> list[Line]:
    """Return a line for each of *sides*, the sides of one contact. It is a changeover contact when
    its two sides share a pin.

    A timed contact has its delay too, such as "NO, on delay 5 s". A contact
    of a selector switch has the positions that close the side.
    """
    pins = [{pin.text for pole in side.poles for pin in pole} for side in sides]
    kind = "changeover, " if len(pins) > 1 and set.intersection(*pins) else ""
    out: list[Line] = []
    for side in sides:
        name = _shown_name(side.owner, side.part) if not out else ""
        what = kind + ("NC" if side.nc else "NO")
        if side.delay is not None:
            what += f", {side.delay}"
        part = side.owner.parts[side.part]
        if isinstance(part, Contact) and part.turn is not None:
            what = f"closed in {' or '.join(part.turn.closing(side.nc))}"
        code = _code(names, side.owner, side.part, side.code, "wire", side.nc)
        out.append((name, _poles(side.ends), what, code))
    return out


def _code(
    names: Mapping[str, object],
    owner: DeviceRec,
    key: str,
    code: Code,
    verb: Verb | None,
    nc: bool = False,
) -> str:
    """Return *code*, which names part *key* of *owner*, with the name of the device in *names*.

    It is the name of the device alone when *verb* reads that as the part.
    """
    rec, name = owner.named_part(key)
    relay = rec.relay_at(name)
    if relay is not None and (known := _relay_name(names, relay)) is not None:
        bare = verb is not None and relay_part(relay, verb, nc) == name
        whole = Code(relay.code, owner.side_mark(key, nc)) if bare else code
        return whole.text(Names({relay: known}))
    bare = verb is not None and default_part(rec, verb, nc) == name
    return _named(names, rec, Code(rec.row_code, owner.side_mark(key, nc)) if bare else code)


def _relay_name(names: Mapping[str, object], relay: Relay) -> str | None:
    """Return the first of *names* that is bound to *relay* of a module, or None."""
    for name, value in names.items():
        same = isinstance(value, RelayRef) and value.plain and value.relay is relay
        if same and not name.startswith("_"):
            return name
    return None


def _shown_name(owner: DeviceRec, key: str) -> str:
    """Return the name of part *key* of *owner* in the first column: `aux[1]`, or `R5.coil`."""
    rec, name = owner.named_part(key)
    relay = rec.relay_at(name)
    return name if relay is None else relay.name + relay.spot(name)


def _named(names: Mapping[str, object], rec: DeviceRec, code: Code) -> str:
    """Return *code* with the name that *rec* has in *names*, or with its tag.

    Return "" when it has no name there and its tag can't stand in, and for a
    device that rows can't name.
    """
    on = rec.row_rec
    if on is None or not on.tagged:
        return ""
    name = name_in(names, on)
    # The tag of this device can be the Python name of another one.
    if name is None and (on.tag in names or not is_name(on.tag)):
        return ""
    return code.text(Names({} if name is None else {on: name}))


def _pin_lines(names: Mapping[str, object], device: Device) -> list[Line]:
    """Return a line for each pin that no line of a part shows, such as an earth pin.

    A relay's pin and the socket screw under it are one connection, so they get one line.
    """
    rec = device._rec
    shown = {
        owner.screw(pin) for _, owner, key in _parts(rec) for pin in owner.parts[key].pin_names
    }
    earths = [name for name, pin in device._pins.items() if pin.function == "Earth"]
    out: list[Line] = []
    for name, pin in device._pins.items():
        owner, own = device._owner(name)
        if owner.screw(own) in shown:
            continue
        shown.add(owner.screw(own))
        what = pin.function or ("spare" if pin.spare else "")
        # A block with no tag of its own names its pin as its host prints it.
        written = rec.written(name) if owner is rec else name
        code = ScrewRef(device, written, owner, own).code
        if earths == [name] and rec.row_rec is rec:
            code = Code(rec.row_code, ".earth")
        out.append(("", owner.number(owner.pins[own]), what, _named(names, rec, code)))
    return out


def _pins(part: Part, number: Callable[[Pin], str]) -> str:
    """Return the pins of *part* as the device prints them: `A1-A2`, or `T1, T2, T3`."""
    if isinstance(part, Through):
        return _poles((number(a), number(b)) for a, b in part.poles)
    if isinstance(part, Load):
        ins = ", ".join(number(pin) for pin in part.pins if pin.function != "Return")
        back = ", ".join(number(pin) for pin in part.pins if pin.function == "Return")
        return _poles([(ins, back)]) if ins and back else ins or back
    return ", ".join(map(number, part.pins))


def _poles(poles: Iterable[tuple[str, str]]) -> str:
    """Return *poles* as `1L1-2T1, 3L2-4T2`. A pin with a hyphen in it gives `+ to -`."""
    return ", ".join(f"{a} to {b}" if "-" in a + b else f"{a}-{b}" for a, b in poles)


# ── strips ──────────────────────────────────────────────────────────────


def _terminal_lines(names: Mapping[str, object], strip: Strip) -> list[Line]:
    """Return a line for each bank and for each run of terminals, in the order of the strip."""
    parts = {key: part for key, part in strip._rec.parts.items() if isinstance(part, Terminal)}
    loose = {key: group for group, keys in strip._loose.items() for key in keys}
    sizes = {bank.name: len(bank.marks) for bank in strip._banks}
    combs = dict(strip._combs)
    groups: dict[str, list[str]] = {}
    for key, part in parts.items():
        groups.setdefault(key if part.bank else part.in_bank or loose[key], []).append(key)
    out: list[Line] = []
    for group, keys in groups.items():
        runs = _runs([(key, parts[key].pins[0].text) for key in keys if not parts[key].bank])
        lines = [(_first_to_last(run), "", _run_code(names, strip, run)) for run in runs]
        if group in parts and parts[group].bank:
            marks = ", ".join(text for text, _, _ in lines)
            what = f"bank of {sizes[group]}" if group in sizes else "bank"
            what += f", comb to {combs[group]}" if group in combs else ""
            bar = (marks, what, _named(names, strip._rec, strip._part_code(group)))
            lines = [bar, *((text, "in the bank", code) for text, _, code in lines)]
        out += [(group if not at else "", *line) for at, line in enumerate(lines)]
    return out


Mark = tuple[str, str]
"""The part of a terminal and its marking, such as ("[7]", "7")."""


def _runs(marks: Sequence[Mark]) -> list[list[Mark]]:
    """Return *marks* in runs of three or more that count up by one, and the others alone.

    On a strip with levels the position counts up, as in 1.3, 2.3 and 3.3.
    """
    runs: list[list[Mark]] = []
    for mark in marks:
        if runs and _next(runs[-1][-1][1]) == mark[1]:
            runs[-1].append(mark)
        else:
            runs.append([mark])
    return [part for run in runs for part in ([run] if len(run) > 2 else [[one] for one in run])]


def _next(marking: str) -> str | None:
    """Return the marking that comes after *marking*: 8 after 7, and 6.3 after 5.3."""
    position, dot, level = marking.partition(".")
    return f"{int(position) + 1}{dot}{level}" if position.isdecimal() else None


def _first_to_last(run: Sequence[Mark]) -> str:
    return " to ".join(dict.fromkeys((run[0][1], run[-1][1])))


def _run_code(names: Mapping[str, object], strip: Strip, run: Sequence[Mark]) -> str:
    keys = [key for key, _ in run]
    if len(keys) == 1:
        return _named(names, strip._rec, strip._row_code(keys[0]))
    ends = [_named(names, strip._rec, strip._part_code(key)) for key in (keys[0], keys[-1])]
    return " to ".join(filter(None, ends))
