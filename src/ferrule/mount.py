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

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from itertools import groupby

from ferrule.findings import Finding, Frame, Where, finding, site
from ferrule.parts import Attach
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
        only one face lists pairs nothing.
        """
        socket = self.socket.attach[self.socket_face]
        plug = self.plug.attach[self.plug_face]
        if socket.numbers is not None and plug.numbers is not None:
            return socket.by_number(plug)
        return list(zip(socket.pins, plug.pins, strict=True)) if socket.pins and plug.pins else []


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
    devices that are mounted on each other in a cycle.
    """

    pairs: list[Pair] = field(default_factory=list)
    called: list[Pair] = field(default_factory=list)
    dropped: list[DeviceRec] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    cycles: set[int] = field(default_factory=set)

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
    for call in calls:
        found += _call(call, order, out)
    found = [p for p in found if not out.is_dropped(p.plug)]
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
    found = _free_plugs(found, out)
    out.pairs = sorted(found, key=_socket_order)
    return out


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
    pairs: list[Pair] = []
    for r in requests:
        x = r.device
        if r.face is not None and r.face not in r.on.attach and r.face not in x.attach:
            # A face that a finding left out has that finding, and the mount adds none.
            if r.face not in r.on.lost | x.lost:
                out.findings.append(_no_face(r))
            out.drop(x)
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
            # covers the device.
            if not (r.face is None and not fits and _lost_home(x, homes)):
                out.findings.append(mistake)
            out.drop(_plug_side(r, fits or _fits(r, homes, {})))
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
    numbered = home.numbers is not None and other.numbers is not None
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
    """Say whether a face of one of *homes* that a finding left out is of a kind that *x* has."""
    kinds = {face.kind for face in x.attach.values()}
    return any(kind in kinds for home in homes for kind in home.lost.values())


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
    on a home device when every way puts it on the same one.
    """
    homes = {id(f.home) for f in fits}
    if fits and len(homes) == 1 and all(f.home.attach[f.home_face].plug for f in fits):
        return fits[0].home
    return r.device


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
    mount = f"{r.receiver.code}.mount()"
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
            hint=f"remove {x.called} from {mount}, or mount it on a device with a free {kinds} {side}",
        )
    if r.face is not None and _fits(replace(r, face=None), homes, taken):
        label = f"does not fit the {r.face} face of {on.called}"
        if r.face not in on.attach:
            label = f"does not fit {on.called} by its {r.face} face"
        return finding(
            "mount-misfit", r.site(label), hint=f"name a face that fits, or leave out {r.face}="
        )
    label = f"fits no face of {on.called}"
    kinds = _and(list(dict.fromkeys(point.kind for point in x.attach.values())))
    if not x.attach:
        hint = f"remove {x.called} from {mount} and wire it in rows, because {x.type} has no face"
    elif not any(point.plug for point in x.attach.values()) and not any(
        point.plug and point.kind in {p.kind for p in x.attach.values()}
        for home in homes
        for point in home.attach.values()
    ):
        hint = (
            f"remove {x.called} from {mount}, or declare the face of {x.type} that goes onto "
            f"{on.called} with plug=True"
        )
    else:
        hint = (
            f"remove {x.called} from {mount}, or mount it on a device with a face of kind {kinds}"
        )
    return finding("mount-misfit", r.site(label), hint=hint)


def _ways(r: Request, fits: list[_Fit]) -> Finding:
    """Return the finding for a device that fits in more than one way.

    The hint names a call with a keyword for each way, when a keyword picks
    each way alone.
    """
    x = r.device
    calls = [_keyword_call(r, f, fits) for f in fits]
    if all(calls):
        hint = "name the face: " + _or([c for c in calls if c])
    else:
        hint = f"change the kinds so that one face of {x.type} fits one face of {r.on.type}"
    return finding("mount-misfit", r.site(f"fits {r.on.called} in {len(fits)} ways"), hint=hint)


def _keyword_call(r: Request, fit: _Fit, fits: list[_Fit]) -> str | None:
    """Return a `.mount()` call whose keyword picks *fit* alone among *fits*, or None."""
    home = fit.home
    receiver = home.code
    x = r.device.code
    if [f for f in fits if f.home is home and f.home_face == fit.home_face] == [fit]:
        return f"{receiver}.mount({fit.home_face}={x})"
    own = [f for f in fits if f.home is home and f.face == fit.face]
    if fit.face not in home.attach and own == [fit]:
        return f"{receiver}.mount({fit.face}={x})"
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

    def partner(p: Pair) -> str:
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
    listed = [partner(p) for p in filled] + [f"{name}={partner(p)}" for name, p in named]
    # The example keyword puts the first device that a call filled onto the first face.
    first = min((p for p in collided[0][1] if p.filled), key=lambda p: p.order)
    receiver = rec.code
    faces = f"the {names[0]} face" if len(names) == 1 else f"the {_and(names)} faces"
    side = f"{shape[0]} {'plugs' if shape[1] else 'sockets'}"
    count = sum(_shape(point) == shape for point in rec.attach.values())
    hint = (
        f"list every device in one call, {receiver}.mount({', '.join(listed)}), or name the "
        f"face of each, such as {receiver}.mount({names[0]}={partner(first)})"
    )
    if len(listed) > count:
        # One call with every device would not fit either, so the hint says so.
        hint = (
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
