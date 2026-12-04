"""The chain of wires from a full device screw (decisions #112).

When the rows put more wires on a device screw than it accepts, the build
runs them from device to device, in the order of the rows. test_resolve.py
builds the drawings in GOOD with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text
from test_ret import panel
from test_strips import build_any

import ferrule
from ferrule import resolve as resolve_module
from ferrule.built import BuiltProject

RELAY = 'R{n} = ControlRelay("R{n}").pin(Return, N1).unused("contact")'
R1, R2, R3, R4 = (RELAY.format(n=n) for n in (1, 2, 3, 4))
SS1 = 'SS1 = LimitSwitch("SS1")'
LS = "\n".join(f'LS{n} = LimitSwitch("LS{n}")' for n in (1, 2, 3))
FU1 = 'FU1 = Fuse("FU1")'
TB1 = 'TB1 = Strip("TB1", [Terminals(4)])'


def typed(classes: str, devices: str, sheet: str) -> str:
    """Return a drawing that declares the device types in *classes* before its devices."""
    head = "from dataclasses import dataclass\n"
    return head + panel(devices, sheet).replace(
        'MAIN = Location("Main")', classes + 'MAIN = Location("Main")', 1
    )


# A relay whose coil input accepts one wire.
ONE_WIRE = '@dataclass(kw_only=True)\nclass OneWire(ControlRelay):\n    a1 = Pin("A1", wires=1)\n'
# A relay whose coil input accepts three wires.
ROOMY = '@dataclass(kw_only=True)\nclass Roomy(ControlRelay):\n    a1 = Pin("A1", wires=3)\n'
# A switch whose output screw accepts three wires.
THREE_WIRES = '@dataclass(kw_only=True)\nclass Big(LimitSwitch):\n    out = Pin("2", wires=3)\n'
# A temperature controller: a power input and two relays with a common each.
CONTROLLER = (
    "@dataclass(kw_only=True)\nclass Controller(Device):\n"
    '    power = Load("L", Return("N"), default=True)\n'
    '    k1 = Contact(no=("C1", "NO1"))\n'
    '    k2 = Contact(no=("C2", "NO2"))\n'
)
STAR = "with power(P):\n    with wire(SS1):\n"

# Each drawing, and its wires that have no rail at either end, in the order of the wire list.
CASES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "three coils": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        [("SS1:2", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")],
    ),
    # Sam's case: the hot wire goes to the controller's power input, then on to the commons
    # of its relays. All three screws are on one device.
    "a controller and its relay commons": (
        typed(
            CONTROLLER,
            f'{FU1}\nPID1 = Controller("PID1").pin(Return, N1)\n{R1}\n{R2}',
            "with power(P, ret=N1):\n    with wire(FU1):\n        load(PID1)\n"
            "        with wire(PID1.k1): load(R1)\n        with wire(PID1.k2): load(R2)",
        ),
        [
            ("FU1:2T1", "PID1:L"),
            ("PID1:L", "PID1:C1"),
            ("PID1:NO1", "R1:A1"),
            ("PID1:C1", "PID1:C2"),
            ("PID1:NO2", "R2:A1"),
        ],
    ),
    # The row names the screw R1:A1 for the wire to R2. The chain goes on from R2.
    "a chain with one link spelled out": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}\n{R4}",
            STAR + "        load(R1)\n"
            '        with power(R1["A1"]): load(R2)\n'
            "        load(R3)\n        load(R4)",
        ),
        [("SS1:2", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1"), ("R3:A1", "R4:A1")],
    ),
    # The coil input of R2 accepts one wire, so R2 can't be in the middle. It goes last.
    "a screw that accepts one wire in the middle": (
        typed(
            ONE_WIRE,
            f"{SS1}\n{R1}\n{R2.replace('ControlRelay(', 'OneWire(')}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        [("SS1:2", "R1:A1"), ("R3:A1", "R2:A1"), ("R1:A1", "R3:A1")],
    ),
    # Three branches of an Or start at SS1:2 and meet on LS1:2. Both screws get a chain.
    "an Or of three branches from one screw": (
        panel(
            f"{SS1}\n{LS}\n{R1}",
            "with power(P):\n    with wire(SS1, Or(LS1, LS2, LS3)): load(R1)",
        ),
        [
            ("SS1:2", "LS1:1"),
            ("LS1:1", "LS2:1"),
            ("LS2:1", "LS3:1"),
            ("LS2:2", "LS1:2"),
            ("LS3:2", "LS2:2"),
            ("LS3:2", "R1:A1"),
        ],
    ),
    # The row names SS1:2 for the wire to R3, so that wire stays on the screw.
    "a row that names the full screw": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + '        load(R1)\n        load(R2)\nwith power(SS1["2"]): load(R3)',
        ),
        [("SS1:2", "R1:A1"), ("R1:A1", "R2:A1"), ("SS1:2", "R3:A1")],
    ),
    # The rows name SS1:2 for the wires to R2 and R3, which fill the screw. So the wire to R1
    # starts at the end of the last of them, R3:A1.
    "rows that name the full screw for two wires": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + '        load(R1)\nwith power(SS1["2"]):\n    load(R2)\n    load(R3)',
        ),
        [("R3:A1", "R1:A1"), ("SS1:2", "R2:A1"), ("SS1:2", "R3:A1")],
    ),
    # A row runs its own wire from R1:A1 to R2:A1. The chain goes through that wire and
    # draws no second wire beside it. R2's wire from SS1:2 stays on the screw.
    "a row's own wire between two devices of the chain": (
        typed(
            ROOMY,
            f"{SS1}\n{R1.replace('ControlRelay(', 'Roomy(')}\n"
            f"{R2.replace('ControlRelay(', 'Roomy(')}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n"
            'with power(R1["A1"]): load(R2)',
        ),
        [("SS1:2", "R1:A1"), ("SS1:2", "R2:A1"), ("R2:A1", "R3:A1"), ("R1:A1", "R2:A1")],
    ),
    # The same rows with plain relays. The chain enters the group of R1 and R2 at R1. It
    # leaves at R2:A1, which has no room, so that group goes last. Every screw has two wires.
    "a row's own wire to a screw with no room": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n"
            'with power(R1["A1"]): load(R2)',
        ),
        [("R3:A1", "R1:A1"), ("SS1:2", "R2:A1"), ("SS1:2", "R3:A1"), ("R1:A1", "R2:A1")],
    ),
    # R1:A1 accepts three wires, R2:A1 two and R3:A1 one. Entering the group of R1 and R2
    # at R1 would leave it at R2, which has no room. So the chain enters at R2 and leaves
    # at R1. R3 has no room either, so it goes last.
    "a group entered at the second device by name": (
        typed(
            ROOMY + ONE_WIRE,
            f"{SS1}\n{R1.replace('ControlRelay(', 'Roomy(')}\n{R2}\n"
            f"{R3.replace('ControlRelay(', 'OneWire(')}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n"
            'with power(R1["A1"]): load(R2)',
        ),
        [("SS1:2", "R1:A1"), ("SS1:2", "R2:A1"), ("R1:A1", "R3:A1"), ("R1:A1", "R2:A1")],
    ),
    # A wire to a terminal stays on the screw. The terminal has picks of its own.
    "a terminal beside two coils": (
        panel(
            f"{SS1}\n{TB1}\n{R1}\n{R2}\n{R3}",
            STAR + "        feed(TB1[1])\n        load(R1)\n        load(R2)\n"
            "with power(TB1[1]): load(R3)",
        ),
        [("SS1:2", "TB1:1"), ("SS1:2", "R1:A1"), ("R1:A1", "R2:A1"), ("TB1:1", "R3:A1")],
    ),
}

# The chained finding of each case: one for each full screw, with the screws of its chain in
# order. A screw that a row's own wire reaches is in the list too.
CHAINED = {
    "three coils": ["SS1:2 is chained to R1:A1, R2:A1, R3:A1."],
    "a controller and its relay commons": ["FU1:2T1 is chained to PID1:L, PID1:C1, PID1:C2."],
    "a chain with one link spelled out": ["SS1:2 is chained to R1:A1, R2:A1, R3:A1, R4:A1."],
    "a screw that accepts one wire in the middle": ["SS1:2 is chained to R1:A1, R3:A1, R2:A1."],
    "an Or of three branches from one screw": [
        "SS1:2 is chained to LS1:1, LS2:1, LS3:1.",
        "LS1:2 is chained to LS2:2, LS3:2, R1:A1.",
    ],
    "a row that names the full screw": ["SS1:2 is chained to R1:A1, R2:A1."],
    "rows that name the full screw for two wires": ["SS1:2 is chained to R3:A1, R1:A1."],
    "a row's own wire between two devices of the chain": [
        "SS1:2 is chained to R1:A1, R2:A1, R3:A1."
    ],
    "a row's own wire to a screw with no room": ["SS1:2 is chained to R3:A1, R1:A1, R2:A1."],
    "a group entered at the second device by name": ["SS1:2 is chained to R2:A1, R1:A1, R3:A1."],
    "a terminal beside two coils": ["SS1:2 is chained to R1:A1, R2:A1."],
}

# Drawings whose wires stay as the rows draw them, with the warning for each full screw.
STARS: dict[str, tuple[str, list[str]]] = {
    "a screw that accepts three wires": (
        typed(
            THREE_WIRES,
            f'SS1 = Big("SS1")\n{R1}\n{R2}\n{R3}',
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        [],
    ),
    # Two screws that accept one wire each can't both be the last link.
    "two screws that accept one wire": (
        typed(
            ONE_WIRE,
            f"{SS1}\n{R1.replace('ControlRelay(', 'OneWire(')}\n"
            f"{R2.replace('ControlRelay(', 'OneWire(')}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        ["SS1:2 has 3 wires, and the screw accepts 2."],
    ),
    # The rows name SS1:2 for the wires to R2 and R3, which fill the screw. Neither relay has
    # room for one more wire, so the chain has nowhere to start.
    "named wires to screws with no room": (
        typed(
            ONE_WIRE,
            f"{SS1}\n{R1}\n{R2.replace('ControlRelay(', 'OneWire(')}\n"
            f"{R3.replace('ControlRelay(', 'OneWire(')}",
            STAR + '        load(R1)\nwith power(SS1["2"]):\n    load(R2)\n    load(R3)',
        ),
        ["SS1:2 has 3 wires, and the screw accepts 2."],
    ),
    # The rows name the screw for every wire.
    "rows that name the screw": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            "with power(P): feed(SS1)\n"
            'with power(SS1["2"]):\n    load(R1)\n    load(R2)\n    load(R3)',
        ),
        ["SS1:2 has 3 wires, and the screw accepts 2."],
    ),
}
GOOD = {name: text for name, (text, _) in CASES.items()} | {
    name: text for name, (text, _) in STARS.items()
}


def on_screws(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the start and end of each wire that has no rail at either end."""
    rails = {"P", "N1", "N2"}
    return [(w.start, w.end) for w in built.wires if not {w.start, w.end} & rails]


def full(built: BuiltProject) -> list[str]:
    return [f.message for f in built.findings if f.code == "screw-full"]


@pytest.mark.parametrize("name", CASES)
def test_the_build_chains_the_wires_of_a_full_screw(tmp_path: Path, name: str) -> None:
    text, expected = CASES[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(f.code, f.level) for f in built.findings] == [("chained", "info")] * len(CHAINED[name])
    assert [f.problem for f in built.findings] == CHAINED[name]
    assert on_screws(built) == expected
    ends = [frozenset((w.start, w.end)) for w in built.wires]
    assert len(set(ends)) == len(ends), "two wires have the same ends"


@pytest.mark.parametrize("name", STARS)
def test_the_wires_stay_when_no_chain_fits(tmp_path: Path, name: str) -> None:
    text, messages = STARS[name]
    _, built = build_any(tmp_path, text)
    assert full(built) == messages
    # No other finding, so no chained finding either.
    assert [f for f in built.findings if f.code != "screw-full"] == []
    assert all(w.chain is None for w in built.wires)
    starts = [w.start for w in built.wires if w.end in ("R1:A1", "R2:A1", "R3:A1")]
    assert starts == ["SS1:2"] * 3


def test_the_spelled_out_chain_builds_as_before(tmp_path: Path) -> None:
    text = panel(
        f"{SS1}\n{R1}\n{R2}",
        STAR + '        load(R1)\n        with power(R1["A1"]):\n            load(R2)',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert on_screws(built) == [("SS1:2", "R1:A1"), ("R1:A1", "R2:A1")]
    assert all(w.chain is None for w in built.wires)


def test_each_wire_of_the_chain_names_the_full_screw(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CASES["three coils"][0], "panel.py")
    chained = [(w.start, w.end, w.chain, w.drawn) for w in built.wires if w.chain is not None]
    assert chained == [
        ("SS1:2", "R1:A1", "SS1:2", ("SS1:2", "R1:A1")),
        ("R1:A1", "R2:A1", "SS1:2", ("SS1:2", "R2:A1")),
        ("R2:A1", "R3:A1", "SS1:2", ("SS1:2", "R3:A1")),
    ]


def test_the_chained_finding_points_at_the_first_wire_that_moved(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, CASES["three coils"][0], "panel.py")
    (found,) = built.findings
    # The wire to R1 stays on SS1:2, so the wire to R2 is the first that moved.
    line = path.read_text(encoding="utf-8").splitlines()[found.where.line - 1]
    assert line.strip() == "load(R2)"
    assert found.hint == (
        "if you'd rather not chain these wires, put a terminal or a distribution block before "
        'these devices, or start each wire at the screw with power(SS1["2"]); the screw then '
        "gets a screw-full warning"
    )


def test_reversed_rows_reverse_the_chain(tmp_path: Path) -> None:
    text = panel(
        f"{SS1}\n{R1}\n{R2}\n{R3}", STAR + "        load(R3)\n        load(R2)\n        load(R1)"
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert on_screws(built) == [("SS1:2", "R3:A1"), ("R3:A1", "R2:A1"), ("R2:A1", "R1:A1")]


def star(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the build keep every wire where the rows draw it, as it did before the chain."""
    monkeypatch.setattr(resolve_module, "chain", lambda model: None)


def summary(built: BuiltProject) -> tuple[object, ...]:
    """Return the points, the wire numbers by point, and the findings but screw-full and chained."""
    return (
        sorted((p.id, p.name, p.origin, sorted(p.pins), p.anchor) for p in built.points),
        sorted((w.point, w.number or "", w.kind, w.sheet or "", w.line) for w in built.wires),
        [(f.code, f.message) for f in built.findings if f.code not in ("screw-full", "chained")],
    )


@pytest.mark.parametrize("name", CASES)
def test_the_chain_changes_only_the_ends_of_wires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    text = CASES[name][0]
    chained = tmp_path / "chained"
    plain = tmp_path / "plain"
    chained.mkdir()
    plain.mkdir()
    path, built = build_text(chained, text, "panel.py")
    ferrule.write_lock(built)
    star(monkeypatch)
    plain_path, drawn = build_text(plain, text, "panel.py")
    ferrule.write_lock(drawn)
    assert summary(built) == summary(drawn)
    assert full(built) == []
    assert full(drawn) != []
    lock = path.with_name("ferrule.lock").read_text(encoding="utf-8")
    assert lock == plain_path.with_name("ferrule.lock").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", CASES)
def test_the_lock_rebuilds_the_same_chain(tmp_path: Path, name: str) -> None:
    path, first = build_text(tmp_path, CASES[name][0], "panel.py")
    ferrule.write_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert again.wires == first.wires
    assert again.findings == first.findings
