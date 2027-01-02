"""Mounting: which face of one device takes which face of another.

A face is an attachment point that a device type declares with `Attach`,
under the name of its attribute. A face is a socket, or a plug when the
type declares it with `plug=True`. `A.mount(B)` pairs a face of B with a
face of A: one plug and one socket of the same kind. The call pairs the
same faces in either direction, so `C1.mount(OL1)` and `OL1.mount(C1)` are
one mounting.

`Device.mount()` records one `Request` for each device that it mounts. The
recorder and the build both call `pair()` on every request of the project,
so they agree on which faces pair. The recorder names the parts of blocks
from the pairs. The build joins the pins of each pair and reports the
mistakes.

Each call pairs its own devices, in the order that it lists them:

- A device outside a list mounts on the receiver, or on a device that the
  call mounted before it. The receiver is the device whose `.mount()` runs.
- A device in a list mounts on the device before it in the list. The
  first device of the list mounts as a device outside a list does.
- A keyword names a face. It names the receiver's face of that name, or
  else the device's own face. A device under a keyword mounts on the
  receiver only.
- A face that the call has paired already takes no other device. A face
  that a keyword of the call names takes no positional device, wherever
  the keyword stands in the call.
- The device must fit in exactly one way. When it fits in two, the call is
  a `mount-misfit`, and its hint names the keyword that picks each way.
- Two faces are interchangeable when neither has pins, both have one
  kind, and both are plugs or both are sockets. They can be on either
  device. The call takes the first free one.
- Two faces with pins are identical when they have one kind and the same
  number of pins, and both are plugs or both are sockets. When the call
  names several devices for the identical faces of the receiver, outside
  a list and with no keyword, it fills those faces in the order of the
  receiver's type (`_fill`). One device for a choice of identical faces
  is a `mount-misfit`, from either side.

Calls add up. A face that two calls pair is a mistake, except among
interchangeable faces. A keyword holds its face in any call. The devices
that several calls put on interchangeable faces of one device take the
other faces in the order of `_call_key`: the tag of each call's
receiver, then the tags of the devices that the call names. Within one
call, they keep the call's order. So the order of the declarations
changes no pair. Identical faces with pins never pool across
calls. Each call fills the faces that no keyword holds from the first
(`_fill_free`), and two calls that do so collide, as a `mount-misfit`.
Devices mounted on each other in a cycle are a `mount-cycle`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import groupby

from ferrule.findings import Finding, Frame, Where, finding, site
from ferrule.hints import Code, Hint, Words, code_list, spread
from ferrule.parts import Attach, Contact, Load, Through
from ferrule.project import DeviceRec, name_order

# A face: the device, and the name of the face in its type.
Face = tuple[DeviceRec, str]

# A sort key for a name (`name_order`), and for a `.mount()` call (`_call_key`).
NameKey = tuple[list[int | str], str]
CallKey = tuple[NameKey, tuple[NameKey, ...]]


@dataclass(frozen=True, eq=False)
class Request:
    """One device that a `.mount()` call mounts.

    `receiver` is the device whose `.mount()` runs. `on` is the device that
    the request mounts `device` on: the receiver, or the device before it
    in a list. `face` is the keyword that names a face, or None. `alone`
    says that the request looks only at the faces of `on`. Without it, the
    request also looks at the devices that the call mounted before it.
    `call` numbers the call. `at` is the argument as the call writes it.
    When the source can't be read, `at` is the call and `token` is the
    device's name. `call_at` is the call.
    """

    receiver: DeviceRec
    on: DeviceRec
    device: DeviceRec
    face: str | None
    alone: bool
    call: int
    at: Where
    call_at: Where
    token: str = ""

    def site(self, label: str = "") -> Frame:
        """Return the frame of the argument, with *label* on its caret."""
        return site(self.at, label, self.token)


@dataclass(frozen=True, eq=False)
class Pair:
    """A plug in a socket, and the request that put it there.

    `home` is the device that the request looked at, the one that does not
    move. `loose` says that the home's face has no pins and that no keyword
    named it, so another face of its kind could take the device instead.
    `other_loose` says the same of the face of the device that the request
    mounts. `order` sorts the request among the requests of every call: the
    key of its call (`_call_key`), then its place in the call. `filled`
    says that the call chose the home's face by the device's place in the
    call, among identical faces that have pins (`_fill`).
    """

    socket: DeviceRec
    socket_face: str
    plug: DeviceRec
    plug_face: str
    request: Request
    home: DeviceRec
    loose: bool
    other_loose: bool
    order: tuple[CallKey, int]
    filled: bool = False

    @property
    def home_face(self) -> Face:
        """The face of the home device."""
        if self.home is self.socket:
            return (self.socket, self.socket_face)
        return (self.plug, self.plug_face)

    @property
    def other_face(self) -> Face:
        """The face of the device that the request mounts."""
        if self.home is self.socket:
            return (self.plug, self.plug_face)
        return (self.socket, self.socket_face)

    def pins(self) -> list[tuple[str, str]]:
        """Return each pin of the socket with the pin of the plug that it takes.

        The list is empty when either face has no pins. Such faces fit
        mechanically. When both faces number their pins, as a connector's
        faces do, a pin takes the pin of the same number. A number that
        only one face lists pairs nothing. When the numbers of the socket
        are the labels of the plug's pins (`by_label`), a pin of the socket
        takes the pin with that label. Otherwise, when the two faces have the
        same marks (`_marks`), a pin takes the pin with its mark, whatever
        the order of each face. Any other two faces pair in order.

        When a finding reports the numbers of a face, some pins can have no
        mate. Those pins pair in order, so that no check reports one of
        them alone.
        """
        socket = self.socket.attach[self.socket_face]
        plug = self.plug.attach[self.plug_face]
        found = self._numbered_pins(socket, plug)
        if socket.misnumbered or plug.misnumbered:
            screws, plugged = {a for a, _ in found}, {b for _, b in found}
            over = (p for p in socket.pins if p not in screws)
            found += zip(over, (p for p in plug.pins if p not in plugged), strict=False)
        return found

    def _numbered_pins(self, socket: Attach, plug: Attach) -> list[tuple[str, str]]:
        """Return the pairs of `pins()` that the numbers and the labels of the two faces make."""
        if socket.numbers is not None and plug.numbers is not None:
            return socket.by_number(plug)
        if not socket.pins or not plug.pins:
            return []
        marks, screws = _marks(self.plug, plug), _marks(self.socket, socket)
        plugged = dict(zip(marks, plug.pins, strict=True))
        same = len(plugged) == len(marks) and sorted(marks) == sorted(screws)
        if same or self.by_label:
            by_mark = zip(socket.pins, screws, strict=True)
            return [(pin, plugged[mark]) for pin, mark in by_mark if mark in plugged]
        return list(zip(socket.pins, plug.pins, strict=True))

    def on_screws(self) -> frozenset[str]:
        """Return the pins of the plug that print the number of the socket's screw under them.

        The wire of such a pin lands on the screw, and the plug has no
        screw of its own there. There are none when every screw has the
        label of its pin.

        A pin keeps its own number when a pole of the socket leads on from
        the screw under it, off the face. A contactor's poles lead on from
        the pins that an overload plugs into. The symbol of the contactor
        prints those, and the overload prints its own. A lamp or a resistor
        across the coil doesn't count, because both its pins are on the face.

        A plug with numbers of its own is a connector, and so is a plug in a
        pre-made cable. They print their own pins too, because the page draws
        the cable's core on the line.
        """
        socket = self.socket.attach[self.socket_face]
        plug = self.plug.attach[self.plug_face]
        if socket.kind == "connector" or plug.numbers is not None or self.socket.type == "Strip":
            return frozenset()
        pins = self.pins()
        if all(self.socket.pins[a].text == self.plug.pins[b].text for a, b in pins):
            return frozenset()
        face = {a for a, _ in pins}
        through = (part for part in self.socket.parts.values() if isinstance(part, Through))
        poles = ({pin.name for pin in pole} for part in through for pole in (*part.poles, *part.nc))
        held = {name for pole in poles if not pole <= face for name in pole}
        return frozenset(b for a, b in pins if a not in held)

    @property
    def by_label(self) -> bool:
        """Whether the `numbers=` of the socket are the labels of the plug's pins."""
        return _states_labels(self.socket, self.socket.attach[self.socket_face])


def _states_labels(rec: DeviceRec, socket: Attach) -> bool:
    """Say whether the `numbers=` of face *socket* on *rec* are the labels of the plug's pins.

    When the plug has numbers of its own, they count as its labels. On a
    connector or a strip, numbers count the pins of a connector, and they
    name no label.
    """
    return socket.numbers is not None and socket.kind != "connector" and rec.type != "Strip"


def _marks(rec: DeviceRec, face: Attach) -> tuple[str, ...]:
    """Return the mark of each pin of *face* on *rec*: its `numbers=`, or else its printed label.

    A socket whose screws have numbers of their own, such as the base of
    four card relays, states the marks of the plug in `numbers=`.
    """
    return _labels_of(rec, face) if face.numbers is None else face.numbers


def _labels_of(rec: DeviceRec, face: Attach) -> tuple[str, ...]:
    """Return the printed label of each pin of *face* on *rec*."""
    return tuple(rec.pins[pin].text if pin in rec.pins else pin for pin in face.pins)


@dataclass
class Mounting:
    """The pairs that every `.mount()` call of a project makes, and its mistakes.

    `pairs` come in the order of the socket's tag (`name_order`), then of
    the socket's faces in its type. `dropped` lists each device that a
    mistake leaves out of mounting. It joins none of its pins, and the
    mistake is its only finding. `called` lists the pairs that each call
    makes, on the faces that hold them once the calls are settled, and
    with the pairs that only a check across calls drops, such as a block on
    two devices. The recorder names the parts of blocks from them. It lists
    no pair between two devices of a cycle. `cycles` holds the ids of the
    devices that are mounted on each other in a cycle. `lost` lists each
    request that makes no pair, because of a mistake that no later call can
    correct. A plug that no device takes yet is not such a mistake.
    `misfits` holds the ids of both devices of each request that makes no
    pair because of a mistake inside its own call, such as a device that
    fits no face. The mistake can be why such a device has no use and no
    tag, so the build reports no `device-unused` and no `untagged` for it.
    `beside` holds the ids of the loads on such a device that have no pin of
    their own to wire, such as a suppressor on a socket. They are in
    `misfits` too, and they give the device no use.
    """

    pairs: list[Pair] = field(default_factory=list)
    called: list[Pair] = field(default_factory=list)
    dropped: list[DeviceRec] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    cycles: set[int] = field(default_factory=set)
    lost: list[Request] = field(default_factory=list)
    misfits: set[int] = field(default_factory=set)
    beside: set[int] = field(default_factory=set)

    def drop(self, rec: DeviceRec) -> None:
        """Add *rec* to `dropped`, once."""
        if not any(rec is other for other in self.dropped):
            self.dropped.append(rec)

    def is_dropped(self, rec: DeviceRec) -> bool:
        """Say whether a mistake leaves *rec* out of mounting."""
        return any(rec is other for other in self.dropped)


def pair(requests: Sequence[Request]) -> Mounting:
    """Return the pairs that *requests* make, and the mistakes in them.

    *requests* come in the order of the calls. Each call pairs its own
    devices (`_call`). Then the pairs of all the calls are checked together
    (`_across`): no face takes two devices, no block has two hosts, and a
    mounted device has no free plug.
    """
    out = Mounting()
    found: list[Pair] = []
    calls = [list(group) for _, group in groupby(requests, key=lambda r: r.call)]
    order = {id(r): (_call_key(call), i) for call in calls for i, r in enumerate(call)}
    wrong: list[Request] = []
    for call in calls:
        made_here = _call(call, order, out)
        found += made_here
        wrong += call if len(made_here) < len(call) else []
    failed = [r for r in wrong if id(r) not in {id(p.request) for p in found}]
    # A device that other calls plug in stays there, so its open pins keep their findings.
    out.dropped = [rec for rec in out.dropped if not _plugged_elsewhere(rec, found, failed)]
    found = [p for p in found if not out.is_dropped(p.plug)]
    fit = {id(p.request) for p in found}
    out.misfits = {id(rec) for r in wrong if id(r) not in fit for rec in (r.device, r.on)}
    out.beside = {id(p.plug) for p in found if id(p.socket) in out.misfits and _load_only(p)}
    out.misfits |= out.beside
    called = list(found)
    found = _one_host(found, out)
    found = _across(found, out)
    # The recorder names blocks by the faces that hold them once the calls are settled.
    settled = {id(p.request): p for p in found}
    found = _cycles(found, out)
    out.called = [
        settled.get(id(p.request), p)
        for p in called
        if not {id(p.plug), id(p.socket)} <= out.cycles
    ]
    found = [p for p in found if not out.is_dropped(p.plug)]
    made = {id(p.request) for p in found}
    out.lost = [r for r in requests if id(r) not in made]
    found = _free_plugs(found, out)
    out.pairs = sorted(found, key=_socket_order)
    out.findings += [found for p in out.pairs if (found := _labels(p)) is not None]
    return out


def _plugged_elsewhere(rec: DeviceRec, found: Iterable[Pair], failed: Iterable[Request]) -> bool:
    """Say whether calls with no mistake about *rec* plug in each of its plugs.

    *found* are the pairs of all calls, and *failed* the requests that make
    none. An interlock can have one plug in a contactor and miss the other
    one because of the mistake. It is then not mounted.
    """
    calls = {r.call for r in failed if rec in (r.device, r.on)}
    taken = {p.plug_face for p in found if p.plug is rec and p.request.call not in calls}
    return bool(taken) and {face for face, at in rec.attach.items() if at.plug} <= taken


def _load_only(p: Pair) -> bool:
    """Say whether the plug of *p* has only loads, with each of their pins on the plug's face."""
    parts = p.plug.parts.values()
    on_face = p.plug.attach[p.plug_face].pins
    return (
        bool(parts) and set(p.plug.pins) <= {*on_face} and all(isinstance(x, Load) for x in parts)
    )


def _labels(p: Pair) -> Finding | None:
    """Return the warning for a pair whose labels leave it open which pin is on which screw.

    Two faces with different labels pair in order. The order can be wrong
    for a changeover contact, because sockets list its common, NC and NO
    screws in different orders. Plain contacts pair in order with no warning.
    A coil that lands on the screws of a contact gets a warning of its own
    (`_stray_coil`).
    """
    socket, plug = p.socket.attach[p.socket_face], p.plug.attach[p.plug_face]
    if not socket.pins or not plug.pins or socket.misnumbered or plug.misnumbered:
        return None
    marks, screws = _marks(p.plug, plug), _marks(p.socket, socket)
    if p.by_label:
        # Numbers that are not the labels of the plug's own pins are the positions of a connector.
        # Two connectors that share a position fit, and either one can have more positions.
        if set(marks) != set(_labels_of(p.plug, plug)) and set(marks) & set(screws):
            return None
        return _unnamed(p, marks, screws) or _stray_coil(p)
    if socket.numbers is not None or sorted(marks) == sorted(screws):
        return None
    stray = _stray_coil(p)
    if stray is not None or not _changeover(p):
        return stray
    lands = _and([f"{mark} lands on {screw}" for mark, screw in zip(marks, screws, strict=True)])
    return finding(
        "mount-misfit",
        p.request.site(f"on {p.plug.called}, {lands}, by their order alone"),
        hint=Hint(_line_text(p, marks), f". It states what lands where now. {_DATASHEET}"),
        level="warning",
    )


def _stray_coil(p: Pair) -> Finding | None:
    """Return the warning for a relay whose coil and contacts are on each other's screws.

    A coil module plugs into a face of kind "coil". So when the socket has
    one across screws of the relay's face, those screws are the coil's.
    A socket with no such face doesn't say which screws are the coil's, and
    gets no warning. A relay whose pins all land on the screws with their
    own labels gets none either.

    The coils of the relay are the parts that move others (`moves`). When its
    type lists none, each load is a coil.
    """
    socket, plug = p.socket.attach[p.socket_face], p.plug.attach[p.plug_face]
    under = {pin: screw for screw, pin in p.pins()}
    screws, pins = p.socket.pins, p.plug.pins
    if all(screws[screw].text == pins[pin].text for pin, screw in under.items()):
        return None
    modules = {
        name: face.pins
        for name, face in p.socket.attach.items()
        if name != p.socket_face
        and (face.kind, face.plug) == ("coil", False)
        and face.pins
        and set(face.pins) <= set(socket.pins)
    }
    held = list(dict.fromkeys(screw for face in modules.values() for screw in face))
    coils = {
        name: part.pin_names
        for name, part in p.plug.parts.items()
        if isinstance(part, Load)
        and (name in p.plug.moves or not p.plug.moves)
        and set(part.pin_names) <= under.keys()
    }
    # The module of a latching relay can be for either coil. A coil that has a pin on the
    # module's screws comes first.
    first = sorted(coils, key=lambda name: -sum(under[pin] in held for pin in coils[name]))
    strays = [name for name in first if any(under[pin] not in held for pin in coils[name])]
    of_coils = list(dict.fromkeys(pin for name in first for pin in coils[name]))
    # A latching relay has two coils, and a module can be across only one of them.
    if not strays or all(pin in of_coils for pin, screw in under.items() if screw in held):
        return None
    # The coil goes on its own screws. A socket that states numbers= says where each pin goes, so
    # any other pin that is on none of the coil's screws stays there. The rest go on the other
    # screws in their order.
    going = of_coils[: len(held)]
    stays = {
        screw: pin
        for pin, screw in under.items()
        if socket.numbers is not None and screw not in held and pin not in going
    }
    order = [*going, *(p for p in plug.pins if p not in going and p not in stays.values())]
    free = [screw for screw in socket.pins if screw not in held and screw not in stays]
    lands = stays | dict(zip([*held, *free], order, strict=True))
    coil = coils[strays[0]]
    on = _and([screws[under[pin]].text for pin in coil])
    its = _and([screws[screw].text for screw in held])
    named = "coil" if strays[0] == "coil" else f"coil `{strays[0]}`"
    faces, say = ("face", "says") if len(modules) == 1 else ("faces", "say")
    those = "coil is" if len(coils) == 1 else "coils are"
    marks = dict(zip(plug.pins, _marks(p.plug, plug), strict=True))
    line = _line_text(p, [marks[lands[screw]] for screw in socket.pins])
    placed = sorted(lands.items(), key=lambda pair: plug.pins.index(pair[1]))
    puts = _and([f"{pins[pin].text} on {screws[screw].text}" for screw, pin in placed])
    return finding(
        "mount-misfit",
        p.request.site(
            f"{_and([pins[pin].text for pin in coil])}, the {named} of {p.plug.called}, land "
            f"on {on}, but the {_and(list(modules))} {faces} of {p.socket.called} {say} that the "
            f"{those} on {its}"
        ),
        hint=Hint(line, f". It puts {puts}. {_DATASHEET}"),
        level="warning",
    )


def _unnamed(p: Pair, marks: Sequence[str], screws: Sequence[str]) -> Finding | None:
    """Return the warning for a socket whose `numbers=` are not the labels of the plug's pins.

    *marks* are the labels of the plug's pins, and *screws* the numbers.
    """
    missing = [mark for mark in marks if mark not in screws]
    stray = [number for number in screws if number not in marks]
    face = p.socket.attach[p.socket_face]
    if not missing and not stray:
        return None
    socket, plug = p.socket.called, p.plug.called
    lacks = [f"{socket} has no screw for {_and(missing)} of {plug}"] if missing else []
    lacks += [f"{plug} has no pin {_or(stray)} for the screws of {socket}"] if stray else []
    site = p.request.site(", and ".join(lacks))
    if face.pins != face.numbers and len(missing) == len(stray):
        # The face names its own screws, so only the entries in numbers= are wrong.
        hint = (
            f"in the numbers= of {p.socket_face} in {p.socket.type}, write {_and(missing)} in "
            f"place of {_and(stray)}"
        )
        return finding("mount-misfit", site, hint=hint, level="warning")
    again = ""
    # Another face of the class, such as `module`, can list a screw that the new class lacks.
    others = [
        name
        for name, other in p.socket.attach.items()
        if other is not face and face.pins == face.numbers and not set(other.pins) <= set(marks)
    ]
    if others:
        again = f". Declare {_and(others)} again too, with the pins of that class"
    hint = Hint(
        f"write a class for the socket whose {p.socket_face} face has each pin of {plug}, such as ",
        _face_text(p, marks),
        ". If its screws print other labels, list those in "
        f"Attach(), and the pins of {plug} in the same order in numbers={again}",
    )
    return finding("mount-misfit", site, hint=hint, level="warning")


_DATASHEET = "When the socket's datasheet says otherwise, change the order in numbers="


def _line_text(p: Pair, numbers: Sequence[str]) -> Hint:
    """Return the start of a hint that gives the line for the socket's face with *numbers*."""
    # The class can rename its screws in `labels`, and its face lists them by their first names.
    first = {new: old for old, new in p.socket.relabeled.items()}
    pins = p.socket.attach[p.socket_face].pins
    face = _face_text(p, [first.get(pin, pin) for pin in pins], numbers)
    kind = p.socket.type
    return Hint(
        f"write this line in {kind}, or in a subclass of your own if ferrule ships {kind}: ", face
    )


def _changeover(p: Pair) -> bool:
    """Say whether the plug has a pin that the NO and the NC side of a contact share."""
    pins = set(p.plug.attach[p.plug_face].pins)
    for part in p.plug.parts.values():
        if isinstance(part, Contact):
            no, nc = ({pin.name for pole in side for pin in pole} for side in (part.poles, part.nc))
            if no & nc & pins:
                return True
    return False


def _face_text(p: Pair, pins: Sequence[str], numbers: Sequence[str] | None = None) -> Code:
    """Return the code that declares the socket's face with *pins* and *numbers*."""
    kind = _quoted([p.socket.attach[p.socket_face].kind])
    stated = "" if numbers is None else f", numbers=({_quoted(numbers)})"
    return Code(f"{p.socket_face} = Attach({_quoted(pins)}, kind={kind}{stated})")


def _quoted(items: Sequence[str]) -> str:
    return ", ".join(json.dumps(item, ensure_ascii=False) for item in items)


def _socket_order(p: Pair) -> tuple[tuple[list[int | str], str], int]:
    return name_order(p.socket.tag), list(p.socket.attach).index(p.socket_face)


def _call_key(call: list[Request]) -> CallKey:
    """Return a sort key for a call that the place of the call in the file does not change.

    The key is the receiver's tag, then the tags of the devices that the
    call names, in the order that it names them.
    """
    return name_order(call[0].receiver.tag), tuple(name_order(r.device.tag) for r in call)


# ── one call ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Fit:
    home: DeviceRec
    home_face: str
    face: str

    def points(self, device: DeviceRec) -> tuple[Attach, Attach]:
        return self.home.attach[self.home_face], device.attach[self.face]


def _call(
    requests: list[Request], order: dict[int, tuple[CallKey, int]], out: Mounting
) -> list[Pair]:
    """Return the pairs that the requests of one call make, in their order.

    A request that fails adds its finding to *out* and drops a device: the
    one with the plug, or the device that it mounts when that is unclear.
    A request can fail only because an earlier device of the call was not
    mounted. The finding about the earlier device then covers it.
    """
    # Each face that the call has paired, with the device on its other side.
    taken: dict[tuple[int, str], DeviceRec] = {}
    # A keyword holds its face for its device, wherever it stands in the call. So a
    # positional device never takes a face that a keyword names, as in X1.mount(K1, s1=K2).
    reserved = {
        (id(r.on), r.face): r.device
        for r in requests
        if r.face is not None and r.face in r.on.attach
    }
    placed: list[DeviceRec] = [requests[0].receiver]
    failed: list[DeviceRec] = []
    pairs: list[Pair] = []
    for r in requests:
        x = r.device
        if r.face is not None and r.face not in r.on.attach and r.face not in x.attach:
            # A face that a finding left out has that finding, and the mount adds none.
            if r.face not in r.on.lost | x.lost:
                out.findings.append(_no_face(r))
            out.drop(_plug_side(r, []))
            continue
        homes = [r.on] if r.alone else placed
        fits = _fits(r, homes, taken)
        held = taken
        if r.face is None:
            fits = [f for f in fits if (id(f.home), f.home_face) not in reserved]
            held = {**reserved, **taken}
        filled = _fill(r, fits, requests)
        mistake = _mistake(r, fits, homes, held, filled=filled)
        if mistake is not None:
            # When the only face left for the device is one that a finding dropped, that finding
            # covers the device. So does the finding about the device that it would go onto.
            any_way = fits or _fits(r, homes, {})
            on_failed = [] if r.alone or any_way else _fits(r, failed, taken)
            if on_failed:
                # The two would take these faces, so the call covers no other device there.
                late = on_failed[0]
                taken[(id(late.home), late.home_face)] = x
                taken[(id(x), late.face)] = late.home
            elif not (r.face is None and not fits and _lost_home(x, homes)):
                out.findings.append(mistake)
            out.drop(_plug_side(r, any_way))
            failed.append(x)
            continue
        fit = fits[0]
        home, other = fit.points(x)
        # A keyword names the face of `on` when `on` has one of that name, else the device's.
        named_home = r.face is not None and r.face in r.on.attach
        named_own = r.face is not None and not named_home
        socket, plug = (fit.home, fit.home_face), (x, fit.face)
        if home.plug:
            socket, plug = plug, socket
        pairs.append(
            Pair(
                socket=socket[0],
                socket_face=socket[1],
                plug=plug[0],
                plug_face=plug[1],
                request=r,
                home=fit.home,
                loose=not home.pins and not named_home,
                other_loose=not other.pins and not named_own,
                order=order[id(r)],
                filled=filled,
            )
        )
        taken[(id(fit.home), fit.home_face)] = x
        taken[(id(x), fit.face)] = fit.home
        placed.append(x)
    return pairs


def _fits(
    r: Request, homes: Sequence[DeviceRec], taken: dict[tuple[int, str], DeviceRec]
) -> list[_Fit]:
    """Return each free face of *homes* that a face of the device of *r* fits, in search order.

    A keyword keeps the faces that it names. It names the face of `on`
    when `on` has a face of that name, and else the device's own face.
    """
    x = r.device
    out: list[_Fit] = []
    for home in homes:
        for home_face, point in home.attach.items():
            if (id(home), home_face) in taken:
                continue
            for face, other in x.attach.items():
                if (id(x), face) in taken or other.kind != point.kind or other.plug == point.plug:
                    continue
                out.append(_Fit(home, home_face, face))
    if r.face is None:
        return out
    if r.face in r.on.attach:
        return [f for f in out if f.home is r.on and f.home_face == r.face]
    return [f for f in out if f.face == r.face]


def _fill(r: Request, fits: list[_Fit], requests: list[Request]) -> bool:
    """Say whether the call puts the device of *r* on the first of identical faces with pins.

    It does when the receiver has two faces or more with pins, of one kind,
    plug and number of pins, and the device fits only those. The call must
    name the device outside a list and with no keyword, and it must name
    another such device in the same way: `X1.mount(K1, K2)` puts K1 on the
    first of those faces and K2 on the next, in the order of the
    receiver's type. One device alone would be a guess, so it stays a
    `mount-misfit` that asks for the face.
    """
    receiver = r.receiver
    if r.face is not None or r.alone or not fits:
        return False
    if any(f.home is not receiver for f in fits) or len({f.face for f in fits}) > 1:
        return False
    first = receiver.attach[fits[0].home_face]
    alike = [p for p in receiver.attach.values() if _shape(p) == _shape(first)]
    if not first.pins or len(alike) < 2:
        return False
    if any(_shape(receiver.attach[f.home_face]) != _shape(first) for f in fits):
        return False
    # Only a device with a face that pairs with these faces, pin for pin, counts.
    several = [
        q
        for q in requests
        if q.face is None
        and not q.alone
        and any(
            p.kind == first.kind and p.plug != first.plug and len(p.pins) == len(first.pins)
            for p in q.device.attach.values()
        )
    ]
    return len(several) > 1


def _shape(point: Attach) -> tuple[str, bool, int]:
    """Return what makes two faces identical: the kind, plug or socket, and the number of pins."""
    return point.kind, point.plug, len(point.pins)


def _mistake(
    r: Request,
    fits: list[_Fit],
    homes: Sequence[DeviceRec],
    taken: dict[tuple[int, str], DeviceRec],
    *,
    filled: bool = False,
) -> Finding | None:
    """Return the finding when the device of *r* has no one way to fit, or None when it fits.

    When *filled* is True, the call chose the first of *fits* by the
    device's place in the call (`_fill`).
    """
    x = r.device
    if not fits:
        return _no_fit(r, homes, taken)
    if not filled and not _interchangeable(x, fits):
        return _ways(r, fits)
    home, other = fits[0].points(x)
    socket, rec = (other, x) if home.plug else (home, fits[0].home)
    # Numbers say which pin takes which, so the counts can differ.
    numbered = None not in (home.numbers, other.numbers) or _states_labels(rec, socket)
    if home.pins and other.pins and len(home.pins) != len(other.pins) and not numbered:
        return finding(
            "mount-misfit",
            r.site(
                f"{home.kind} has {len(other.pins)} pins on {x.called} and "
                f"{len(home.pins)} on {fits[0].home.called}"
            ),
            hint=f"list the same number of pins in both {home.kind} faces",
        )
    return None


def _lost_home(x: DeviceRec, homes: Sequence[DeviceRec]) -> bool:
    """Say whether *x* could fit one of *homes* by a face, of either device, that a finding left out."""

    def shares(lost: DeviceRec, other: DeviceRec) -> bool:
        return not {*lost.lost.values()}.isdisjoint(face.kind for face in other.attach.values())

    return any(shares(home, x) or shares(x, home) for home in homes)


def _interchangeable(x: DeviceRec, fits: list[_Fit]) -> bool:
    """Say whether every way in *fits* to mount *x* is as good as the first.

    The faces on each side must have no pins, or be one face. A mechanical
    interlock has two plugs with no pins and of one kind, and it makes no
    difference which one goes onto a contactor.
    """
    homes = list(dict.fromkeys((id(f.home), f.home_face) for f in fits))
    faces = list(dict.fromkeys(f.face for f in fits))
    if len(homes) > 1 and any(f.home.attach[f.home_face].pins for f in fits):
        return False
    if len(faces) > 1:
        points = [x.attach[face] for face in faces]
        return not any(p.pins for p in points) and len({(p.kind, p.plug) for p in points}) == 1
    return True


def _plug_side(r: Request, fits: list[_Fit]) -> DeviceRec:
    """Return the device of a failed request that has the plug, or the device it mounts if unclear.

    *fits* are the ways that the device could fit, free or not. The plug is
    on a home device when every way puts it on the same one. When the two
    devices fit in no way, a block goes onto the other device. So
    `B1.mount(M1)` and `M1.mount(B1)` return the same device.
    """
    if fits:
        homes = {id(f.home) for f in fits}
        if len(homes) == 1 and all(f.home.attach[f.home_face].plug for f in fits):
            return fits[0].home
        return r.device
    blocks = [rec for rec in (r.device, r.on) if rec.parts_on_host]
    return blocks[0] if len(blocks) == 1 else r.device


def _no_face(r: Request) -> Finding:
    """Return the finding for a keyword that names no face of either device."""
    x, on = r.device, r.on
    names = list(dict.fromkeys([*on.attach, *x.attach]))
    if names:
        hint = f"write a face of {on.called} or {x.called}: " + _or([f"{n}=" for n in names])
    else:
        hint = f"remove {r.face}=. Neither {on.type} nor {x.type} has a face"
    return finding(
        "mount-face",
        site(r.call_at, f"{on.called} and {x.called} have no face {r.face}", f"{r.face}="),
        hint=hint,
    )


def _no_fit(
    r: Request, homes: Sequence[DeviceRec], taken: dict[tuple[int, str], DeviceRec]
) -> Finding:
    """Return the finding for a device that fits no free face."""
    x, on = r.device, r.on
    remove = Hint(f"remove {x.called} from ", Code(r.receiver.code, ".mount()"))
    blocked = _fits(r, homes, {})
    if blocked:
        # Each face that fits is taken by a device that this call mounted before.
        sockets = [f for f in blocked if not f.home.attach[f.home_face].plug] or blocked
        holders = list(dict.fromkeys(taken[(id(f.home), f.home_face)].called for f in sockets))
        places = list(dict.fromkeys(f.home.called for f in sockets))
        kinds = _and(list(dict.fromkeys(f.home.attach[f.home_face].kind for f in sockets)))
        side = "plug" if sockets[0].home.attach[sockets[0].home_face].plug else "socket"
        count = len({(id(f.home), f.home_face) for f in sockets})
        noun = side if count == 1 else f"{side}s"
        verb = "takes" if len(holders) == 1 else "take"
        return finding(
            "mount-misfit",
            r.site(f"{_and(holders)} already {verb} the {kinds} {noun} on {_and(places)}"),
            hint=Hint(remove, f", or mount it on a device with a free {kinds} {side}"),
        )
    if r.face is not None and _fits(replace(r, face=None), homes, taken):
        label = f"does not fit the {r.face} face of {on.called}"
        if r.face not in on.attach:
            label = f"does not fit {on.called} by its {r.face} face"
        return finding(
            "mount-misfit", r.site(label), hint=f"name a face that fits, or leave out {r.face}="
        )
    label = f"fits no face of {on.called}"
    hint: Words
    kinds = _and(list(dict.fromkeys(point.kind for point in x.attach.values())))
    plugs = _and(list(dict.fromkeys(point.kind for point in on.attach.values() if point.plug)))
    if plugs and _plug_side(r, []) is on:
        # The receiver is the device that goes onto another one, such as a contact block.
        hint = f"mount {on.called} on a device with a face of kind {plugs}, and not on {x.called}"
    elif not x.attach:
        hint = Hint(remove, f" and wire it in rows, because {x.type} has no face")
    elif not any(point.plug for point in x.attach.values()) and not any(
        point.plug and point.kind in {p.kind for p in x.attach.values()}
        for home in homes
        for point in home.attach.values()
    ):
        hint = Hint(
            remove,
            f", or declare the face of {x.type} that goes onto {on.called} with plug=True",
        )
    else:
        hint = Hint(remove, f", or mount it on a device with a face of kind {kinds}")
    return finding("mount-misfit", r.site(label), hint=hint)


def _ways(r: Request, fits: list[_Fit]) -> Finding:
    """Return the finding for a device that fits in more than one way.

    The hint names a call with a keyword for each way, when a keyword picks
    each way alone.
    """
    x = r.device
    calls = [_keyword_call(r, f, fits) for f in fits]
    hint: Words
    if None not in calls:
        hint = Hint("name the face: ", spread([c for c in calls if c is not None], last=" or "))
    else:
        hint = f"change the kinds so that one face of {x.type} fits one face of {r.on.type}"
    return finding("mount-misfit", r.site(f"fits {r.on.called} in {len(fits)} ways"), hint=hint)


def _keyword_call(r: Request, fit: _Fit, fits: list[_Fit]) -> Code | None:
    """Return a `.mount()` call whose keyword picks *fit* alone among *fits*, or None."""
    home = fit.home
    receiver = home.code
    x = r.device.code
    if [f for f in fits if f.home is home and f.home_face == fit.home_face] == [fit]:
        return Code(receiver, f".mount({fit.home_face}=", x, ")")
    own = [f for f in fits if f.home is home and f.face == fit.face]
    if fit.face not in home.attach and own == [fit]:
        return Code(receiver, f".mount({fit.face}=", x, ")")
    return None


# ── all calls ──────────────────────────────────────────────────────────


def _across(found: list[Pair], out: Mounting) -> list[Pair]:
    """Return *found* with the faces of interchangeable pairs settled, less the pairs in conflict.

    A face that two pairs use, other than a loose one, is a mistake. The
    loose pairs on one kind of face of one device take the free faces of
    that kind in the order of `Pair.order`. More of them than faces is a
    mistake too. Each mistake drops the device with the plug of each pair.
    """
    found = _fill_free(found)
    fixed: dict[tuple[int, str], list[Pair]] = {}
    faces: dict[tuple[int, str], Face] = {}
    pools: dict[tuple[int, str, bool], list[Pair]] = {}
    sides: dict[tuple[int, str, bool], Face] = {}
    for p in found:
        for face, loose in ((p.other_face, p.other_loose), (p.home_face, p.loose)):
            rec, name = face
            if loose:
                point = rec.attach[name]
                key = (id(rec), point.kind, point.plug)
                pools.setdefault(key, []).append(p)
                sides[key] = face
            else:
                fixed.setdefault((id(rec), name), []).append(p)
                faces[(id(rec), name)] = face
    bad: set[int] = set()
    # Calls that fill the same faces by place collide on each of them. One finding says so.
    refilled: dict[int, list[tuple[Face, list[Pair]]]] = {}
    for key in sorted(fixed, key=lambda k: _face_order(faces[k])):
        pairs = fixed[key]
        if len(pairs) > 1:
            if any(p.filled for p in pairs):
                refilled.setdefault(key[0], []).append((faces[key], pairs))
            else:
                out.findings.append(_twice(faces[key], pairs))
            bad |= {id(p) for p in pairs}
    out.findings += [_refilled(collided, found) for collided in refilled.values()]
    settled: dict[int, Pair] = {}
    for key in sorted(pools, key=lambda k: _face_order(sides[k])):
        rec, name = sides[key]
        point = rec.attach[name]
        free = [
            name
            for name, other in rec.attach.items()
            if other.kind == point.kind
            and other.plug == point.plug
            and not other.pins
            and (id(rec), name) not in fixed
        ]
        pairs = sorted(pools[key], key=lambda p: p.order)
        if len(pairs) > len(free):
            # The finding counts every face of the kind, with the devices that keywords put there.
            alike = [n for n, other in rec.attach.items() if _shape(other) == _shape(point)]
            held = [p for n in alike for p in fixed.get((id(rec), n), [])]
            out.findings.append(_full(rec, point, len(alike), held + pairs))
            bad |= {id(p) for p in pairs}
            continue
        for p, name in zip(pairs, free, strict=False):
            settled[id(p)] = _moved(settled.get(id(p), p), rec, name)
    for p in found:
        if id(p) in bad:
            out.drop(p.plug)
    return [settled.get(id(p), p) for p in found if id(p) not in bad]


def _fill_free(found: list[Pair]) -> list[Pair]:
    """Return *found* with the pairs that each call fills by place on the faces that keywords leave.

    A keyword in any call holds its face. Each call that fills identical
    faces with pins by place (`_fill`) takes the faces that no keyword
    holds, from the first, in the order of the call. So `X1.mount(K1, K2)`
    with `X1.mount(s1=K3)` puts K1 and K2 on s2 and s3, as one call with
    all three does. Two calls that fill the same faces still collide there.
    """
    held: set[tuple[int, str]] = set()
    for p in found:
        if not p.filled:
            for (rec, name), loose in ((p.other_face, p.other_loose), (p.home_face, p.loose)):
                if not loose:
                    held.add((id(rec), name))
    calls: dict[tuple[int, int], list[Pair]] = {}
    for p in found:
        if p.filled:
            calls.setdefault((p.request.call, id(p.home)), []).append(p)
    moved: dict[int, Pair] = {}
    for pairs in calls.values():
        rec = pairs[0].home
        shape = _shape(rec.attach[pairs[0].home_face[1]])
        free = [
            name
            for name, point in rec.attach.items()
            if _shape(point) == shape and (id(rec), name) not in held
        ]
        for p, name in zip(sorted(pairs, key=lambda p: p.order), free, strict=False):
            moved[id(p)] = _moved(p, rec, name)
    return [moved.get(id(p), p) for p in found]


def _moved(p: Pair, rec: DeviceRec, name: str) -> Pair:
    """Return *p* with the face *name* of *rec* in place of the one that its call took."""
    if p.socket is rec:
        return replace(p, socket_face=name)
    return replace(p, plug_face=name)


def _face_order(face: Face) -> tuple[tuple[list[int | str], str], int]:
    rec, name = face
    return name_order(rec.tag), list(rec.attach).index(name)


def _sites(pairs: Sequence[Pair]) -> list[Frame]:
    """Return the frame of each request of *pairs*: the last one in the file, then the rest in order."""
    requests = sorted((p.request for p in pairs), key=lambda r: (r.at.file, r.at.line, r.at.col))
    return [r.site() for r in requests[-1:] + requests[:-1]]


def _partners(rec: DeviceRec, pairs: Sequence[Pair]) -> str:
    """Return the devices that *pairs* mount *rec* with, as a sentence names them."""
    others = [p.plug if p.socket is rec else p.socket for p in pairs]
    tags = _tags(others)
    if len(tags) == 1 and len(others) > 1:
        return f"{tags[0]} {'twice' if len(others) == 2 else f'{len(others)} times'}"
    return _and(tags)


def _twice(face: Face, pairs: list[Pair]) -> Finding:
    """Return the finding for a face that several calls pair, other than a loose one."""
    rec, name = face
    partners = _partners(rec, pairs)
    if rec.attach[name].plug:
        problem = f"{rec.called} is mounted on {partners}, and it has one plug."
        if sum(point.plug for point in rec.attach.values()) > 1:
            problem = (
                f"{rec.called} is mounted on {partners} by its {name} face, which takes one device."
            )
        hint = f"mount {rec.called} once, on one device"
    else:
        problem = (
            f"{partners} are mounted on the {name} face of {rec.called}, which takes one device."
        )
        hint = f"mount one device only on the {name} face of {rec.called}"
    return finding("mount-twice", *_sites(pairs), problem=problem, hint=hint)


def _refilled(collided: list[tuple[Face, list[Pair]]], found: list[Pair]) -> Finding:
    """Return the finding for the faces of one device that several calls fill by place.

    Faces with pins never pool across calls. Each call fills the faces that
    no keyword holds from the first, so two calls that fill them collide
    there. *collided* lists each face with the pairs on it, and *found*
    holds every pair. The hint writes one call: every device that a call
    fills by place, in the order of the calls, then every device that a
    keyword puts on one of these faces, by its keyword. When that call
    would mount more devices than the faces hold, the hint says so instead.
    """
    rec = collided[0][0][0]
    names = [name for (_, name), _ in collided]
    pairs = [p for _, on in collided for p in on]
    shape = _shape(rec.attach[names[0]])

    def partner(p: Pair) -> Code:
        other = p.plug if p.socket is rec else p.socket
        return other.code

    def face_on_rec(p: Pair) -> str | None:
        for face_rec, name in (p.home_face, p.other_face):
            if face_rec is rec and _shape(rec.attach[name]) == shape:
                return name
        return None

    filled = sorted((p for p in found if p.filled and p.home is rec), key=lambda p: p.order)
    filled = [p for p in filled if face_on_rec(p) is not None]
    named = [(face_on_rec(p), p) for p in found if not p.filled]
    named = sorted(
        ((name, p) for name, p in named if name is not None),
        key=lambda item: list(rec.attach).index(item[0]),
    )
    listed = [partner(p) for p in filled] + [Code(f"{name}=", partner(p)) for name, p in named]
    # The example keyword puts the first device that a call filled onto the first face.
    first = min((p for p in collided[0][1] if p.filled), key=lambda p: p.order)
    receiver = rec.code
    faces = f"the {names[0]} face" if len(names) == 1 else f"the {_and(names)} faces"
    side = f"{shape[0]} {'plugs' if shape[1] else 'sockets'}"
    count = sum(_shape(point) == shape for point in rec.attach.values())
    hint = Hint(
        "list every device in one call, ",
        Code(receiver, ".mount(", code_list(listed), ")"),
        ", or name the face of each, such as ",
        Code(receiver, f".mount({names[0]}=", partner(first), ")"),
    )
    if len(listed) > count:
        # One call with every device would not fit either, so the hint says so.
        hint = Hint(
            f"mount {len(listed) - count} of these {len(listed)} devices on another device, "
            f"because {rec.called} has {count} {side}"
        )
    return finding(
        "mount-misfit",
        *_sites(pairs),
        problem=f"{_partners(rec, pairs)} are mounted on {faces} of {rec.called}, because "
        f"{len({p.request.call for p in filled})} calls fill the {side} of {rec.called} by place, "
        "and each call starts at the first free one.",
        hint=hint,
    )


def _full(rec: DeviceRec, point: Attach, count: int, pairs: list[Pair]) -> Finding:
    """Return the finding for more devices than *rec* has interchangeable faces.

    *rec* has *count* faces like *point*, and *pairs* put a device on them.
    """
    side = "plug" if point.plug else "socket"
    partners = _partners(rec, pairs)
    has = f"one {point.kind} {side}" if count == 1 else f"{count} {point.kind} {side}s"
    many = "one device only" if count == 1 else f"{count} devices only"
    if point.plug:
        problem = f"{rec.called} is mounted on {partners}, and it has {has}."
        hint = f"mount {rec.called} on {many}"
    else:
        problem = f"{partners} are mounted on {rec.called}, which has {has}."
        hint = f"mount {many} on {rec.called}"
    return finding("mount-twice", *_sites(pairs), problem=problem, hint=hint)


def _one_host(found: list[Pair], out: Mounting) -> list[Pair]:
    """Return *found* less the pairs of each block that is mounted on two devices.

    A block names its parts on its host, so it can have one host only.
    """
    hosts: dict[int, list[Pair]] = {}
    for p in found:
        if p.plug.parts_on_host:
            hosts.setdefault(id(p.plug), []).append(p)
    for pairs in hosts.values():
        tags = _tags([p.socket for p in pairs])
        if len(tags) > 1:
            block = pairs[0].plug
            out.findings.append(
                finding(
                    "mount-twice",
                    *_sites(pairs),
                    problem=f"{block.called} is mounted on {_and(tags)}, and a block can have one "
                    "host only.",
                    hint=f"mount {block.called} on one device only",
                )
            )
            out.drop(block)
    return [p for p in found if not out.is_dropped(p.plug)]


def _cycles(found: list[Pair], out: Mounting) -> list[Pair]:
    """Return *found* less the pairs of the devices that are mounted on each other in a cycle.

    A device is in a cycle when its plugs lead, from host to host, back to
    itself, as when `B1.mount(plug=B2)` and `B2.mount(plug=B1)` put each
    block on the other. No panel can hold that, so it is `mount-cycle`.
    """
    hosts: dict[int, set[int]] = {}
    recs: dict[int, DeviceRec] = {}
    for p in found:
        hosts.setdefault(id(p.plug), set()).add(id(p.socket))
        recs[id(p.plug)], recs[id(p.socket)] = p.plug, p.socket

    def below(start: int) -> set[int]:
        seen: set[int] = set()
        todo = list(hosts.get(start, ()))
        while todo:
            at = todo.pop()
            if at not in seen:
                seen.add(at)
                todo += hosts.get(at, ())
        return seen

    reach = {node: below(node) for node in recs}
    looped = [node for node in recs if node in reach[node]]
    groups: list[list[int]] = []
    for node in looped:
        if not any(node in group for group in groups):
            groups.append(
                [other for other in looped if other in reach[node] and node in reach[other]]
            )
    for group in sorted(groups, key=lambda g: _tags([recs[n] for n in g])):
        inside = set(group)
        pairs = [p for p in found if id(p.plug) in inside and id(p.socket) in inside]
        tags = _tags([recs[n] for n in group])
        out.findings.append(
            finding(
                "mount-cycle",
                *_sites(pairs),
                problem=f"{_and(tags)} are mounted on each other.",
                hint="remove one of these .mount() calls",
            )
        )
        out.cycles |= inside
        for rec in (recs[n] for n in group):
            out.drop(rec)
    return [p for p in found if not out.is_dropped(p.plug)]


def _free_plugs(found: list[Pair], out: Mounting) -> list[Pair]:
    """Return *found* less the pairs of each mounted device that has a plug in no socket."""
    used: dict[int, list[Pair]] = {}
    for p in found:
        used.setdefault(id(p.plug), []).append(p)
    for pairs in used.values():
        rec = pairs[0].plug
        taken = {p.plug_face for p in pairs}
        free = [name for name, point in rec.attach.items() if point.plug and name not in taken]
        if not free:
            continue
        what = f"{rec.called} has a plug that no device takes"
        if len(free) > 1:
            what = f"{rec.called} has {len(free)} plugs that no device takes"
        faces = "face clips" if len(free) == 1 else "faces clip"
        hint = f"mount {rec.called} on the device that its {_and(free)} {faces} to"
        if len(pairs) == 1:
            out.findings.append(finding("mount-free-plug", pairs[0].request.site(what), hint=hint))
        else:
            out.findings.append(
                finding("mount-free-plug", *_sites(pairs), problem=f"{what}.", hint=hint)
            )
        out.drop(rec)
    return [p for p in found if not out.is_dropped(p.plug)]


def _tags(recs: Sequence[DeviceRec]) -> list[str]:
    """Return the name of each of *recs* once, in `name_order`, as a message names it."""
    return sorted(dict.fromkeys(rec.called for rec in recs), key=name_order)


def _and(items: Sequence[str]) -> str:
    """Return *items* joined as a list in a sentence: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _or(items: Sequence[str]) -> str:
    """Return *items* joined as a choice in a sentence: "A", "A or B", "A, B or C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} or {items[-1]}"
