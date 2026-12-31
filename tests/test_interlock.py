"""A mechanical interlock: one device mounted on two contactors, and its rule.

The device types here exist only for the tests. Their labels come from no
datasheet, so none of them belongs in the type catalog.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from test_build import build_all, build_text, caret_text, found
from test_fitting import line_of

import ferrule
from ferrule.connect import collect
from ferrule.lock import read_lock
from ferrule.resolve import resolve
from ferrule.view import DeviceView, device_views

TYPES = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Load, Through
from ferrule.rules import check_interlock


@dataclass(kw_only=True)
class SideContactor(Device):
    coil = Load("A1", Return("A2"), default=True)
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True)
    aux = Contact(nc=("21", "22"))
    side = Attach(kind="side")
    front = Attach(kind="front")


@dataclass(kw_only=True)
class ShopInterlock(MechInterlock):
    left = Attach(kind="side", plug=True)
    right = Attach(kind="side", plug=True)


@dataclass(kw_only=True)
class HelperInterlock(Device):
    left = Attach(kind="side", plug=True)
    right = Attach(kind="side", plug=True)

    @staticmethod
    def check(view):
        return check_interlock(view)


@dataclass(kw_only=True)
class OddInterlock(HelperInterlock):
    right = Attach(kind="top", plug=True)


@dataclass(kw_only=True)
class SideAux(Device):
    parts_on_host = True
    block = Contact(no=("53", "54"))
    plug = Attach(kind="side", plug=True)


@dataclass(kw_only=True)
class FrontNC(Device):
    parts_on_host = True
    block = Contact(nc=("41", "42"))
    plug = Attach(kind="front", plug=True)


@dataclass(kw_only=True)
class TwinNC(FrontNC):
    back = Attach(kind="front", plug=True)


MAIN = Location("Main")
FIELD = Location("Field")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
"""

HOST = '    {tag} = SideContactor("{tag}").mount({fitted}).pin(Return, DC_0V).spare({spare})\n'


def pair(
    row1: str = "LS1.no, C2.aux.nc",
    row2: str = "LS2.no, C1.aux.nc",
    *,
    interlock: str = "HelperInterlock",
    fitted1: str = "MI1",
    fitted2: str = "MI1",
    spare1: str = '"poles"',
    spare2: str = '"poles"',
    extra: str = "",
) -> str:
    """Return a drawing of a reversing pair, C1 and C2, and an interlock MI1.

    *fitted1* and *fitted2* are what C1 and C2 mount. *row1* and
    *row2* are the headers of the rows that load their coils. *extra* holds
    declarations that come before C1.
    """
    return (
        TYPES + "with MAIN:\n"
        '    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
        f'    MI1 = {interlock}("MI1")\n'
        + extra
        + HOST.format(tag="C1", fitted=fitted1, spare=spare1)
        + HOST.format(tag="C2", fitted=fitted2, spare=spare2)
        + 'with Sheet("S"):\n'
        "    with power(DC_24V):\n"
        f"        with wire({row1}): load(C1)\n"
        f"        with wire({row2}): load(C2)\n"
    )


NO_NC = {"row1": "LS1.no", "row2": "LS2.no", "spare1": '"poles", "aux"', "spare2": '"poles", "aux"'}
C3 = 'with MAIN:\n    C3 = SideContactor("C3").mount(MI1).spare()\n'
AUX1 = '    AUX1 = SideAux("AUX1").spare()\n'

CLEAN = pair()
NONE = pair(**NO_NC)
ONE_MISSING = pair(row2="LS2.no", spare1='"poles", "aux"')
ONE_HOST = pair(fitted2="")
THREE_HOSTS = pair() + C3
TAKEN = pair(fitted2="MI1, AUX1", extra=AUX1)
TAKEN_FIRST = TAKEN.replace(".mount(MI1, AUX1)", ".mount(AUX1, MI1)")
TWO_PLACES = pair().replace(
    HOST.format(tag="C2", fitted="MI1", spare='"poles"'),
    "with FIELD:\n" + HOST.format(tag="C2", fitted="MI1", spare='"poles"'),
)
ONE_KIND_TWICE = pair(interlock="OddInterlock")
ON_A_BLOCK = pair(
    row1="LS1.no, C2.block.nc",
    fitted2="MI1, NC2",
    spare2='"poles", "aux"',
    extra='    NC2 = FrontNC("NC2")\n',
)


# ── the pair and its rule ───────────────────────────────────────────────


@pytest.mark.parametrize("interlock", ["HelperInterlock", "ShopInterlock"])
def test_a_reversing_pair_with_cross_ncs(tmp_path: Path, interlock: str) -> None:
    _, built = build_text(tmp_path, pair(interlock=interlock), "panel.py")
    assert built.findings == []
    # MI1 is its own BOM line, with two hosts and no pins.
    mi1 = next(d for d in built.devices if d.tag == "MI1")
    assert (mi1.type, mi1.host, mi1.hosts, mi1.location, mi1.points) == (
        interlock,
        None,
        ("C1", "C2"),
        "Main",
        {},
    )


@pytest.mark.parametrize("interlock", ["HelperInterlock", "ShopInterlock"])
def test_a_pair_with_no_electrical_interlock(tmp_path: Path, interlock: str) -> None:
    text = NONE.replace('HelperInterlock("MI1")', f'{interlock}("MI1")')
    path, built = build_text(tmp_path, text, "panel.py")
    assert [(f.code, f.level, f.message) for f in built.findings] == [
        ("interlock-not-in-series", "warning", "no NC contact of C2 is in series with C1.coil"),
        ("interlock-not-in-series", "warning", "no NC contact of C1 is in series with C2.coil"),
    ]
    first = found(built.findings, "interlock-not-in-series", path, line_of(text, "load(C1)"))
    assert caret_text(first) == "C1"
    assert first.hint == "put an NC contact of C2 in series with the coil of C1"
    found(built.findings, "interlock-not-in-series", path, line_of(text, "load(C2)"))


def test_a_pair_with_one_nc_missing(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, ONE_MISSING, "panel.py")
    assert [f.code for f in built.findings] == ["interlock-not-in-series"]
    finding = found(
        built.findings, "interlock-not-in-series", path, line_of(ONE_MISSING, "load(C2)")
    )
    assert finding.message == "no NC contact of C1 is in series with C2.coil"


def test_the_generic_interlock_on_the_generic_contactor(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'MAIN = Location("Main")\n'
        'DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")\n'
        "with MAIN:\n"
        '    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
        '    MI1 = MechInterlock("MI1")\n'
        '    C1 = Contactor("C1", aux="NO").mount(MI1).pin(Return, DC_0V).spare("poles", "aux")\n'
        '    C2 = Contactor("C2", aux="NO").mount(MI1).pin(Return, DC_0V).spare("poles", "aux")\n'
        'with Sheet("S"):\n'
        "    with power(DC_24V):\n"
        "        with wire(LS1.no): load(C1)\n"
        "        with wire(LS2.no): load(C2)\n"
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.message for f in built.findings] == [
        "no NC contact of C2 is in series with C1.coil",
        "no NC contact of C1 is in series with C2.coil",
    ]


@pytest.mark.parametrize("interlock", ["HelperInterlock", "ShopInterlock"])
def test_the_rule_reads_the_default_load_only(tmp_path: Path, interlock: str) -> None:
    # C1 and C2 also have a lamp, a Load that no NC contact breaks.
    lamp = '    lamp = Load("X1", Return("X2"))\n'
    text = (
        pair(interlock=interlock).replace(
            '    aux = Contact(nc=("21", "22"))\n', '    aux = Contact(nc=("21", "22"))\n' + lamp
        )
        + "    with power(DC_24V): load(C1.lamp)\n"
        + "    with power(DC_24V): load(C2.lamp)\n"
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []


def test_an_nc_contact_on_a_block_counts_as_its_hosts(tmp_path: Path) -> None:
    # NC2 fits C2's front socket, so C2.block.nc is C2's own NC contact in C1's coil circuit.
    _, built = build_text(tmp_path, ON_A_BLOCK, "panel.py")
    assert built.findings == []


def views(tmp_path: Path, text: str) -> dict[str, DeviceView]:
    """Return the view of each device in *text*, by tag."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    return {view.tag: view for view in device_views(model)}


def test_a_device_view_lists_both_hosts(tmp_path: Path) -> None:
    every = views(tmp_path, CLEAN)
    mi1, c1, c2 = every["MI1"], every["C1"], every["C2"]
    assert (mi1.hosts, mi1.host, mi1.pins) == ((c1, c2), None, ())
    assert c1.mounted == (mi1,) and c2.mounted == (mi1,)
    assert c1.parts["aux"].nc == (("21", "22"),)
    # C1's coil has power, and none once C2's NC contact opens.
    assert c1.powered("coil")
    assert not c1.powered("coil", [(c2, "aux")])
    assert c1.powered("coil", [(c1, "aux")])
    assert not c1.powered("side")


@pytest.mark.parametrize("reads", ["LS1.no", "LS1.no, C2.aux.nc"])
def test_a_coil_with_a_second_feed_from_another_supply_has_power(
    tmp_path: Path, reads: str
) -> None:
    """The second feed goes past the NC contact of C2, and a fuse joins the two minuses."""
    second = (
        '    P, M = Rail.supply("P", neutral="M", volts="24vdc")\n'
        '    FU1 = Fuse("FU1").pin("1", M).pin("2", DC_0V)\n'
        '    LS3 = LimitSwitch("LS3")\n'
        '    TB = Strip("TB", S=Terminals(4, wires=5))\n'
    )
    text = pair(reads, extra=second).replace("load(C1)", "feed(TB[1])")
    text += "    with power(P), wire(LS3.no): feed(TB[1])\n    with power(TB[1]): load(C1)\n"
    _, built = build_text(tmp_path, text, "panel.py")
    (finding,) = [f for f in built.findings if f.code == "interlock-not-in-series"]
    assert finding.message == "no NC contact of C2 is in series with C1.coil"


# ── how many hosts ──────────────────────────────────────────────────────


def test_an_interlock_listed_in_one_host(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, ONE_HOST, "panel.py")
    assert [f.code for f in built.findings] == ["mount-free-plug"]
    finding = found(built.findings, "mount-free-plug", path, line_of(ONE_HOST, "C1 = "))
    assert finding.message == "MI1 has a plug that no device takes"
    assert caret_text(finding) == "MI1"
    assert finding.hint == "mount MI1 on the device that its right face clips to"


def test_an_interlock_listed_in_three_hosts(tmp_path: Path) -> None:
    path, built = build_all(tmp_path, THREE_HOSTS)
    assert [f.code for f in built.findings] == ["mount-twice"]
    finding = found(built.findings, "mount-twice", path, line_of(THREE_HOSTS, "C3 = "))
    assert finding.message == "MI1 is mounted on C1, C2 and C3, and it has 2 side plugs."
    assert finding.hint == "mount MI1 on 2 devices only"
    assert [f.where.line for f in finding.frames] == [
        line_of(THREE_HOSTS, "C3 = "),
        line_of(THREE_HOSTS, "C1 = "),
        line_of(THREE_HOSTS, "C2 = "),
    ]
    assert [caret_text(finding, i) for i in range(3)] == ["MI1"] * 3
    # None of the three hosts holds MI1.
    mi1 = next(d for d in built.devices if d.tag == "MI1")
    assert (mi1.host, mi1.hosts) == (None, ())
    assert views(tmp_path, THREE_HOSTS)["MI1"].hosts == ()


def test_an_interlock_listed_twice_in_one_host(tmp_path: Path) -> None:
    text = CLEAN.replace(
        HOST.format(tag="C2", fitted="MI1", spare='"poles"'),
        HOST.format(tag="C2", fitted="MI1, MI1", spare='"poles"'),
    )
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["mount-twice"]
    finding = found(built.findings, "mount-twice", path, line_of(text, "C2 = "))
    assert finding.message == "MI1 is listed twice"
    assert finding.hint == "list MI1 once"


def test_two_hosts_that_take_the_same_plug(tmp_path: Path) -> None:
    # OddInterlock has one side plug and one top plug, and C1 and C2 each have a side socket.
    path, built = build_text(tmp_path, ONE_KIND_TWICE, "panel.py")
    assert [f.code for f in built.findings] == ["mount-twice"]
    finding = found(built.findings, "mount-twice", path, line_of(ONE_KIND_TWICE, "C2 = "))
    assert finding.message == "MI1 is mounted on C1 and C2, and it has one side plug."
    assert finding.hint == "mount MI1 on one device only"
    assert [caret_text(finding, i) for i in range(2)] == ["MI1", "MI1"]


# A device whose mounting has a mistake has no hosts, so its rule finds nothing to check.
IN_ERROR = {
    "misfit": (pair(**NO_NC, fitted2="AUX1, MI1", extra=AUX1), "mount-misfit"),
    "one plug taken twice": (pair(**NO_NC, interlock="OddInterlock"), "mount-twice"),
    "three hosts": (pair(**NO_NC) + C3, "mount-twice"),
    "one host": (pair(**NO_NC, fitted2=""), "mount-free-plug"),
}


@pytest.mark.parametrize(("text", "code"), list(IN_ERROR.values()), ids=list(IN_ERROR))
def test_an_interlock_in_error_reports_only_its_listing(
    tmp_path: Path, text: str, code: str
) -> None:
    _, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == [code]
    view = views(tmp_path, text)
    assert view["MI1"].hosts == ()
    assert view["MI1"] not in view["C1"].mounted + view["C2"].mounted


NC1 = '    NC1 = FrontNC("NC1")\n'


def test_a_block_listed_in_two_hosts(tmp_path: Path) -> None:
    text = pair(fitted1="NC1", fitted2="NC1", extra=NC1, **NO_NC)
    text = text.replace('    MI1 = HelperInterlock("MI1")\n', "")
    path, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["mount-twice"]
    finding = found(built.findings, "mount-twice", path, line_of(text, "    C2 = "))
    assert finding.message == "NC1 is mounted on C1 and C2, and a block can have one host only."
    assert finding.hint == "mount NC1 on one device only"
    assert [f.where.line for f in finding.frames] == [
        line_of(text, "    C2 = "),
        line_of(text, "    C1 = "),
    ]
    # Both hosts name the parts of NC1. The build drops NC1, so it has no hosts.
    project = ferrule.record(path)
    names = {rec.tag: rec.names for rec in project.devices}
    assert "block" in names["C1"] and "block" in names["C2"]
    assert project.device("NC1").named_on is None
    nc1 = next(d for d in built.devices if d.tag == "NC1")
    assert (nc1.host, nc1.hosts) == (None, ())


# ── the order of the declarations ───────────────────────────────────────

STACK_TYPES = """\


@dataclass(kw_only=True)
class Operator(Device):
    seat = Attach(kind="pb")


@dataclass(kw_only=True)
class StackNC(Device):
    parts_on_host = True
    block = Contact(nc=("11", "12"))
    plug = Attach(kind="pb", plug=True)
    seat = Attach(kind="pb")


@dataclass(kw_only=True)
class LowerNC(StackNC):
    block = Contact(nc=("21", "22"))
"""


def in_order(order: tuple[str, ...], before: str, hosts: dict[str, str], rows: str) -> str:
    """Return a drawing that declares *before*, then the lines of *hosts* in *order*, then *rows*."""
    return (
        TYPES
        + STACK_TYPES
        + "with MAIN:\n"
        + '    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")\n'
        + before
        + "".join(hosts[tag] for tag in order)
        + 'with Sheet("S"):\n    with power(DC_24V):\n'
        + rows
    )


def host(tag: str, fitted: str, spare: str = '"poles", "aux"', more: str = "") -> str:
    return HOST.format(tag=tag, fitted=fitted, spare=spare).replace("\n", more + "\n")


ROWS = "        with wire(LS1.no): load(C1)\n        with wire(LS2.no): load(C2)\n"
CROSS = "        with wire(LS1.no, C2.block.nc): load(C1)\n        with wire(LS2.no, C1.block.nc): load(C2)\n"
TWO = {"C1": host("C1", "NC1"), "C2": host("C2", "NC1")}
C3_LINE = '    C3 = SideContactor("C3").mount(MI1).spare()\n'
PERMUTED = {
    "interlock in three hosts": (
        '    MI1 = HelperInterlock("MI1")\n',
        {"C1": host("C1", "MI1"), "C2": host("C2", "MI1"), "C3": C3_LINE},
        ROWS,
    ),
    "block with two plugs in two hosts": ('    NC1 = TwinNC("NC1")\n', TWO, ROWS),
    "block with one plug in two hosts": ('    NC1 = FrontNC("NC1")\n', TWO, ROWS),
    "pin on the line of the first host": (
        '    NC1 = FrontNC("NC1")\n',
        {"C1": host("C1", "NC1", more='.pin("41", DC_24V)'), "C2": host("C2", "NC1")},
        ROWS,
    ),
    "rows that use the block on each host": ('    NC1 = FrontNC("NC1")\n', TWO, CROSS),
    # B2 and B3 each have a plug and a seat, so seat= says that B3 goes on B2.
    "block in two stacks": (
        '    B3 = LowerNC("B3")\n'
        '    B2 = StackNC("B2").mount(seat=B3)\n' + host("C1", "") + host("C2", ""),
        {
            "PB1": '    PB1 = Operator("PB1").mount(B2)\n',
            "PB2": '    PB2 = Operator("PB2").mount(B3)\n',
        },
        "        with wire(LS1.no, PB1.block[1].nc, PB1.block[2].nc): load(C1)\n"
        "        with wire(LS2.no, PB2.block.nc): load(C2)\n",
    ),
}


def outcome(tmp_path: Path, text: str) -> dict[str, object]:
    """Return what must not depend on the order of the declarations.

    The names of derived points and the order of the hosts in a message do.
    """
    _, built = build_all(tmp_path, text)
    project = ferrule.record(tmp_path / "panel.py")
    return {
        "findings": sorted(
            (f.code, f.level, sorted(f.message.replace(",", "").split()), f.hint)
            for f in built.findings
        ),
        "devices": sorted(
            (d.tag, d.host, sorted(d.hosts), sorted(pin for pin, p in d.points.items() if p))
            for d in built.devices
        ),
        "points": sorted(sorted(map(str, p.pins)) for p in built.points),
        "names": sorted(
            (rec.tag, sorted((name, owner.tag, key) for name, (owner, key) in rec.names.items()))
            for rec in project.devices
        ),
        "hosts": sorted(
            (tag, [h.tag for h in v.hosts]) for tag, v in views(tmp_path, text).items()
        ),
    }


@pytest.mark.parametrize(("before", "hosts", "rows"), list(PERMUTED.values()), ids=list(PERMUTED))
def test_the_order_of_the_hosts_changes_nothing(
    tmp_path: Path, before: str, hosts: dict[str, str], rows: str
) -> None:
    results = [
        outcome(tmp_path, in_order(order, before, hosts, rows))
        for order in itertools.permutations(hosts)
    ]
    findings, points = results[0]["findings"], results[0]["points"]
    assert isinstance(findings, list) and isinstance(points, list)
    # The listing finding is the only one.
    assert [code for code, *_ in findings] == ["mount-twice"]
    # Rows and .pin() reach no pin of a block that the build dropped.
    assert not [pin for pins in points for pin in pins if pin.split(":")[0] in ("NC1", "B3")]
    assert all(result == results[0] for result in results[1:])


# ── the socket that the interlock takes ─────────────────────────────────


def test_a_side_block_after_the_interlock_finds_the_socket_taken(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TAKEN, "panel.py")
    assert [f.code for f in built.findings] == ["mount-misfit"]
    finding = found(built.findings, "mount-misfit", path, line_of(TAKEN, "C2 = "))
    assert finding.message == "MI1 already takes the side socket on C2"
    assert caret_text(finding) == "AUX1"


def test_an_interlock_after_a_side_block_finds_the_socket_taken(tmp_path: Path) -> None:
    # MI1 does not fit C2, so the misfit is its only finding: no plug is reported free.
    path, built = build_text(tmp_path, TAKEN_FIRST, "panel.py")
    assert [f.code for f in built.findings] == ["mount-misfit"]
    finding = found(built.findings, "mount-misfit", path, line_of(TAKEN_FIRST, "C2 = "))
    assert finding.message == "AUX1 already takes the side socket on C2"
    assert caret_text(finding) == "MI1"


# ── location ────────────────────────────────────────────────────────────


def test_an_interlock_between_hosts_in_two_locations(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_PLACES, "panel.py")
    assert [f.code for f in built.findings] == ["mount-location"]
    finding = found(built.findings, "mount-location", path, line_of(TWO_PLACES, "C1 = "))
    assert finding.message == (
        "MI1 is mounted on C1 in Main and C2 in Field, and it can be in one place only."
    )
    assert finding.hint == "declare C1 and C2 in the same Location block"
    # A frame at each .mount() call, in the order of MI1's plugs.
    assert [f.where.line for f in finding.frames] == [
        line_of(TWO_PLACES, "C1 = "),
        line_of(TWO_PLACES, "C2 = "),
    ]
    assert [caret_text(finding, i) for i in range(2)] == ["MI1", "MI1"]
    assert [f.label for f in finding.frames] == ["C1 is in Main", "C2 is in Field"]


def test_an_interlock_declared_away_from_both_hosts(tmp_path: Path) -> None:
    text = CLEAN.replace('    MI1 = HelperInterlock("MI1")\n', "").replace(
        "with MAIN:\n", 'with FIELD:\n    MI1 = HelperInterlock("MI1")\nwith MAIN:\n', 1
    )
    path, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["mount-location"]
    # The caret is on the .mount() call of MI1's first plug.
    finding = found(built.findings, "mount-location", path, line_of(text, "C1 = "))
    assert finding.message == "mounted on C1 and C2, which are in Main"
    assert finding.hint == "declare MI1 in the same Location block as C1 and C2"
