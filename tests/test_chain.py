"""The chain of wires from a full device screw.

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
from texts import printed, without_ratings

import ferrule
from ferrule import chain as chain_module
from ferrule import resolve as resolve_module
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.lock import lock_entry, read_lock

RELAY = 'R{n} = ControlRelay("R{n}").pin(Return, N1).spare("contact")'
R1, R2, R3, R4 = (RELAY.format(n=n) for n in (1, 2, 3, 4))
SS1 = 'SS1 = LimitSwitch("SS1")'
LS = "\n".join(f'LS{n} = LimitSwitch("LS{n}")' for n in (1, 2, 3))
FU1 = 'FU1 = Fuse("FU1")'
TB1 = 'TB1 = Strip("TB1", T=Terminals(4))'


def typed(classes: str, devices: str, sheet: str) -> str:
    """Return a drawing that declares the device types in *classes* before its devices."""
    head = (
        "from dataclasses import dataclass\n"
        "from ferrule.device import Device\n"
        "from ferrule.parts import Contact, Load, Pin\n"
    )
    return head + panel(devices, sheet).replace(
        'MAIN = Location("Main")', classes + 'MAIN = Location("Main")', 1
    )


# A relay whose coil input accepts one wire.
ONE_WIRE = '@dataclass(kw_only=True)\nclass OneWire(ControlRelay):\n    a1 = Pin("A1", wires=1)\n'
# A relay whose coil input accepts three wires.
ROOMY = '@dataclass(kw_only=True)\nclass Roomy(ControlRelay):\n    a1 = Pin("A1", wires=3)\n'
# A switch whose output screw accepts three wires.
THREE_WIRES = '@dataclass(kw_only=True)\nclass Big(LimitSwitch):\n    out = Pin("14", wires=3)\n'
# A temperature controller: a power input and two relays with a common each.
CONTROLLER = (
    "@dataclass(kw_only=True)\nclass Controller(Device):\n"
    '    power = Load("L", Return("N"), default=True)\n'
    '    k1 = Contact(no=("C1", "NO1"))\n'
    '    k2 = Contact(no=("C2", "NO2"))\n'
)
STAR = "with power(P):\n    with wire(SS1.no):\n"

# Each drawing, and its wires that have no rail at either end, in the order of the wire list.
CASES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "three coils": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        [("SS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")],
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
            ("FU1:2", "PID1:L"),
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
        [("SS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1"), ("R3:A1", "R4:A1")],
    ),
    # The coil input of R2 accepts one wire, so R2 can't be in the middle. It goes last.
    "a screw that accepts one wire in the middle": (
        typed(
            ONE_WIRE,
            f"{SS1}\n{R1}\n{R2.replace('ControlRelay(', 'OneWire(')}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)",
        ),
        [("SS1:14", "R1:A1"), ("R3:A1", "R2:A1"), ("R1:A1", "R3:A1")],
    ),
    # Three branches of an Or start at SS1:14 and meet on LS1:14. Both screws get a chain.
    "an Or of three branches from one screw": (
        panel(
            f"{SS1}\n{LS}\n{R1}",
            "with power(P):\n    with wire(SS1.no, Or(LS1.no, LS2.no, LS3.no)): load(R1)",
        ),
        [
            ("SS1:14", "LS1:13"),
            ("LS1:13", "LS2:13"),
            ("LS2:13", "LS3:13"),
            ("LS2:14", "LS1:14"),
            ("LS3:14", "LS2:14"),
            ("LS3:14", "R1:A1"),
        ],
    ),
    # The row names SS1:14 for the wire to R3, so that wire stays on the screw.
    "a row that names the full screw": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + '        load(R1)\n        load(R2)\nwith power(SS1["14"]): load(R3)',
        ),
        [("SS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("SS1:14", "R3:A1")],
    ),
    # The rows name SS1:14 for the wires to R2 and R3, which fill the screw. So the wire to R1
    # starts at the end of the last of them, R3:A1.
    "rows that name the full screw for two wires": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + '        load(R1)\nwith power(SS1["14"]):\n    load(R2)\n    load(R3)',
        ),
        [("R3:A1", "R1:A1"), ("SS1:14", "R2:A1"), ("SS1:14", "R3:A1")],
    ),
    # A row runs its own wire from R1:A1 to R2:A1. The chain goes through that wire and
    # draws no second wire beside it. R2's wire from SS1:14 stays on the screw.
    "a row's own wire between two devices of the chain": (
        typed(
            ROOMY,
            f"{SS1}\n{R1.replace('ControlRelay(', 'Roomy(')}\n"
            f"{R2.replace('ControlRelay(', 'Roomy(')}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n"
            'with power(R1["A1"]): load(R2)',
        ),
        [("SS1:14", "R1:A1"), ("SS1:14", "R2:A1"), ("R2:A1", "R3:A1"), ("R1:A1", "R2:A1")],
    ),
    # The same rows with plain relays. The chain enters the group of R1 and R2 at R1. It
    # leaves at R2:A1, which has no room, so that group goes last. Every screw has two wires.
    "a row's own wire to a screw with no room": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n"
            'with power(R1["A1"]): load(R2)',
        ),
        [("R3:A1", "R1:A1"), ("SS1:14", "R2:A1"), ("SS1:14", "R3:A1"), ("R1:A1", "R2:A1")],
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
        [("SS1:14", "R1:A1"), ("SS1:14", "R2:A1"), ("R1:A1", "R3:A1"), ("R1:A1", "R2:A1")],
    ),
    # A wire to a terminal stays on the screw. The terminal has picks of its own.
    "a terminal beside two coils": (
        panel(
            f"{SS1}\n{TB1}\n{R1}\n{R2}\n{R3}",
            STAR + "        feed(TB1[1])\n        load(R1)\n        load(R2)\n"
            "with power(TB1[1]): load(R3)",
        ),
        [("SS1:14", "TB1:1"), ("SS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("TB1:1", "R3:A1")],
    ),
}

# The chained finding of each case: one for each full screw, with the screws of its chain in
# order. A screw that a row's own wire reaches is in the list too.
CHAINED = {
    "three coils": ["SS1:14 is chained to R1:A1, R2:A1, R3:A1."],
    "a controller and its relay commons": ["FU1:2 is chained to PID1:L, PID1:C1, PID1:C2."],
    "a chain with one link spelled out": ["SS1:14 is chained to R1:A1, R2:A1, R3:A1, R4:A1."],
    "a screw that accepts one wire in the middle": ["SS1:14 is chained to R1:A1, R3:A1, R2:A1."],
    "an Or of three branches from one screw": [
        "LS1:14 is chained to LS2:14, LS3:14, R1:A1.",
        "SS1:14 is chained to LS1:13, LS2:13, LS3:13.",
    ],
    "a row that names the full screw": ["SS1:14 is chained to R1:A1, R2:A1."],
    "rows that name the full screw for two wires": ["SS1:14 is chained to R3:A1, R1:A1."],
    "a row's own wire between two devices of the chain": [
        "SS1:14 is chained to R1:A1, R2:A1, R3:A1."
    ],
    "a row's own wire to a screw with no room": ["SS1:14 is chained to R3:A1, R1:A1, R2:A1."],
    "a group entered at the second device by name": ["SS1:14 is chained to R2:A1, R1:A1, R3:A1."],
    "a terminal beside two coils": ["SS1:14 is chained to R1:A1, R2:A1."],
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
        ["SS1:14 has 3 wires, and the screw accepts 2."],
    ),
    # The rows name SS1:14 for the wires to R2 and R3, which fill the screw. Neither relay has
    # room for one more wire, so the chain has nowhere to start.
    "named wires to screws with no room": (
        typed(
            ONE_WIRE,
            f"{SS1}\n{R1}\n{R2.replace('ControlRelay(', 'OneWire(')}\n"
            f"{R3.replace('ControlRelay(', 'OneWire(')}",
            STAR + '        load(R1)\nwith power(SS1["14"]):\n    load(R2)\n    load(R3)',
        ),
        ["SS1:14 has 3 wires, and the screw accepts 2."],
    ),
    # The rows name the screw for every wire.
    "rows that name the screw": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}",
            "with power(P): feed(SS1.no)\n"
            'with power(SS1["14"]):\n    load(R1)\n    load(R2)\n    load(R3)',
        ),
        ["SS1:14 has 3 wires, and the screw accepts 2."],
    ),
}
GOOD = {name: text for name, (text, _) in CASES.items()} | {
    name: text for name, (text, _) in STARS.items()
}


def on_screws(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the start and end of each wire that has no rail at either end."""
    rails = {"P", "N1", "N2"}
    return [
        (str(w.start), str(w.end)) for w in built.wires if not {str(w.start), str(w.end)} & rails
    ]


def full(built: BuiltProject) -> list[str]:
    return [f.message for f in built.findings if f.code == "screw-full"]


@pytest.mark.parametrize("name", CASES)
def test_the_build_chains_the_wires_of_a_full_screw(tmp_path: Path, name: str) -> None:
    text, expected = CASES[name]
    _, built = build_text(tmp_path, text, "panel.py")
    assert [(f.code, f.level) for f in without_ratings(built.findings)] == [
        ("chained", "info")
    ] * len(CHAINED[name])
    assert [f.problem for f in without_ratings(built.findings)] == CHAINED[name]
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
    starts = [str(w.start) for w in built.wires if str(w.end) in ("R1:A1", "R2:A1", "R3:A1")]
    assert starts == ["SS1:14"] * 3


def test_the_spelled_out_chain_builds_as_before(tmp_path: Path) -> None:
    text = panel(
        f"{SS1}\n{R1}\n{R2}",
        STAR + '        load(R1)\n        with power(R1["A1"]):\n            load(R2)',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert on_screws(built) == [("SS1:14", "R1:A1"), ("R1:A1", "R2:A1")]
    assert all(w.chain is None for w in built.wires)


def test_each_wire_of_the_chain_names_the_full_screw(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, CASES["three coils"][0], "panel.py")
    chained = printed(
        [(w.start, w.end, w.chain, w.drawn) for w in built.wires if w.chain is not None]
    )
    assert chained == [
        ("SS1:14", "R1:A1", "SS1:14", ("SS1:14", "R1:A1")),
        ("R1:A1", "R2:A1", "SS1:14", ("SS1:14", "R2:A1")),
        ("R2:A1", "R3:A1", "SS1:14", ("SS1:14", "R3:A1")),
    ]


def test_the_chained_finding_points_at_the_first_wire_that_moved(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, CASES["three coils"][0], "panel.py")
    (found,) = built.findings
    # The wire to R1 stays on SS1:14, so the wire to R2 is the first that moved.
    line = path.read_text(encoding="utf-8").splitlines()[found.where.line - 1]
    assert line.strip() == "load(R2)"
    assert found.hint == (
        "if you'd rather not chain these wires, put a terminal or a distribution block before "
        'these devices, or start each wire at the screw with power(SS1["14"]); the screw then '
        "gets a screw-full warning"
    )


def test_reversed_rows_reverse_the_chain(tmp_path: Path) -> None:
    text = panel(
        f"{SS1}\n{R1}\n{R2}\n{R3}", STAR + "        load(R3)\n        load(R2)\n        load(R1)"
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert on_screws(built) == [("SS1:14", "R3:A1"), ("R3:A1", "R2:A1"), ("R2:A1", "R1:A1")]


def star(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the build keep every wire where the rows draw it, as it did before the chain."""
    monkeypatch.setattr(resolve_module, "chain", lambda model: None)


def summary(built: BuiltProject) -> tuple[object, ...]:
    """Return the points, the wire numbers by point, and the findings but screw-full and chained."""
    return (
        sorted((p.id, p.name, p.origin, sorted(p.pins), p.locked) for p in built.points),
        sorted((w.point, w.number or "", w.kind, w.sheet or 0, w.line) for w in built.wires),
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
    # The lock is the same, but for the table of chains.
    lock = path.with_name("ferrule.lock").read_text(encoding="utf-8")
    chains = "".join(f"{lock_entry(str(c.screw), tuple(map(str, c.path)))}\n" for c in built.chains)
    plain_lock = plain_path.with_name("ferrule.lock").read_text(encoding="utf-8")
    assert lock == f"{plain_lock}\n[chains]\n{chains}"


@pytest.mark.parametrize("name", CASES)
def test_the_lock_rebuilds_the_same_chain(tmp_path: Path, name: str) -> None:
    path, first = build_text(tmp_path, CASES[name][0], "panel.py")
    ferrule.write_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert again.wires == first.wires
    assert again.findings == first.findings


# ── the lock keeps the chain ──────────────────────────

THREE = CASES["three coils"][0]
REVERSED = panel(
    f"{SS1}\n{R1}\n{R2}\n{R3}", STAR + "        load(R3)\n        load(R2)\n        load(R1)"
)
FORWARD = [("SS1:14", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1")]


def locked(tmp_path: Path, text: str, entry: str) -> tuple[Path, BuiltProject]:
    """Build *text* with a lock that holds only the chain *entry*, and return the lock and the build."""
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f"[chains]\n{entry}\n", encoding="utf-8")
    _, built = build_any(tmp_path, text)
    return lock, built


def stale(built: BuiltProject) -> list[tuple[str, int, str, str]]:
    """Return the label, the line, the level and the hint of each lock-chain finding."""
    return [
        (f.frames[0].label, f.where.line, f.level, f.hint)
        for f in built.findings
        if f.code == "lock-chain"
    ]


def test_the_lock_records_each_chain_and_reads_it_back(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, THREE, "panel.py")
    assert ferrule.new_chains(built) == {"SS1:14": ("R1:A1", "R2:A1", "R3:A1")}
    assert ferrule.write_lock(built)
    lock = path.with_name("ferrule.lock")
    assert lock.read_text(encoding="utf-8").endswith(
        '\n[chains]\n"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]\n'
    )
    assert printed(read_lock(lock).chains) == {"SS1:14": ("R1:A1", "R2:A1", "R3:A1")}
    again = ferrule.build(ferrule.record(path))
    assert printed([(c.screw, c.origin) for c in again.chains]) == [("SS1:14", "lock")]
    assert ferrule.new_chains(again) == {}
    assert ferrule.write_lock(again) is False


def test_reversed_rows_keep_the_locked_chain(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, THREE, "panel.py")
    ferrule.write_lock(built)
    path.write_text(REVERSED, encoding="utf-8")
    again = ferrule.build(ferrule.record(path))
    # The wire list follows the rows, so it lists the same wires in another order.
    assert sorted(on_screws(again)) == sorted(FORWARD)
    assert [f.problem for f in again.findings] == ["SS1:14 is chained to R1:A1, R2:A1, R3:A1."]
    # Without the lock, the chain follows the reversed rows.
    path.with_name("ferrule.lock").unlink()
    assert on_screws(ferrule.build(ferrule.record(path))) == [
        ("SS1:14", "R3:A1"),
        ("R3:A1", "R2:A1"),
        ("R2:A1", "R1:A1"),
    ]


def test_a_chain_written_by_hand_is_followed(tmp_path: Path) -> None:
    _, built = locked(tmp_path, THREE, '"SS1:14" = ["R2:A1", "R3:A1", "R1:A1"]')
    assert on_screws(built) == [("R3:A1", "R1:A1"), ("SS1:14", "R2:A1"), ("R2:A1", "R3:A1")]
    assert printed([(c.path, c.origin) for c in built.chains]) == [
        (("R2:A1", "R3:A1", "R1:A1"), "lock")
    ]
    assert stale(built) == []


def test_a_locked_chain_may_enter_a_group_at_another_device(tmp_path: Path) -> None:
    # The rules enter the group of R1 and R2 at R1 (CHAINED). The entry enters it at R2 and
    # leaves it at R1.
    text = CASES["a row's own wire between two devices of the chain"][0]
    _, built = locked(tmp_path, text, '"SS1:14" = ["R2:A1", "R1:A1", "R3:A1"]')
    assert stale(built) == []
    assert on_screws(built) == [
        ("SS1:14", "R1:A1"),
        ("SS1:14", "R2:A1"),
        ("R1:A1", "R3:A1"),
        ("R1:A1", "R2:A1"),
    ]


def test_a_locked_chain_from_a_named_wire_is_followed(tmp_path: Path) -> None:
    text = CASES["rows that name the full screw for two wires"][0]
    _, built = locked(tmp_path, text, '"SS1:14" = ["R2:A1", "R1:A1"]')
    assert stale(built) == []
    assert on_screws(built) == [("R2:A1", "R1:A1"), ("SS1:14", "R2:A1"), ("SS1:14", "R3:A1")]


R5 = RELAY.format(n=5)
SS2 = 'SS2 = LimitSwitch("SS2")'
# Two full screws: SS1:14 feeds R1, R2 and R3, and SS2:14 feeds R3, R4 and R5.
SHARED = panel(
    f"{SS1}\n{SS2}\n{R1}\n{R2}\n{R3}\n{R4}\n{R5}",
    "with power(P):\n    with wire(SS1.no):\n        load(R1)\n        load(R2)\n        load(R3)\n"
    "    with wire(SS2.no):\n        load(R3)\n        load(R4)\n        load(R5)",
)
SHARES_HINT = (
    "the chain of SS2:14 may pass a screw of this one. To chain these wires, put a terminal or a "
    "distribution block before the devices. Otherwise each wire runs as the rows draw it, and "
    "`ferrule lock` deletes this entry"
)


# Each lock entry that the build can't follow, with the label of its lock-chain warning and the
# chain that the build made by the rows instead, or None for no chain.
STALE: dict[str, tuple[str, str, str, tuple[str, ...] | None]] = {
    "a device joined the chain": (
        panel(
            f"{SS1}\n{R1}\n{R2}\n{R3}\n{R4}",
            STAR + "        load(R1)\n        load(R2)\n        load(R3)\n        load(R4)",
        ),
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]',
        "the entry does not list the devices of the chain",
        ("R1:A1", "R2:A1", "R3:A1", "R4:A1"),
    ),
    "a device left the chain": (
        THREE,
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1", "R4:A1"]',
        "the entry does not list the devices of the chain",
        ("R1:A1", "R2:A1", "R3:A1"),
    ),
    "the order no longer fits": (
        CASES["a screw that accepts one wire in the middle"][0],
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]',
        "the chain no longer fits the screws",
        ("R1:A1", "R3:A1", "R2:A1"),
    ),
    # The entry enters the group of R1 and R2 at R1 and leaves it at R2, whose screw has no
    # room for the link to R3.
    "a group entered where its exit has no room": (
        CASES["a group entered at the second device by name"][0],
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]',
        "the chain no longer fits the screws",
        ("R2:A1", "R1:A1", "R3:A1"),
    ),
    # A row from SS2 reaches R3, so the chains of SS1:14 and SS2:14 may pass the same screws.
    # Neither screw gets a chain, with or without the entry.
    "a chain that shares a screw": (
        SHARED,
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1", "SS2:14"]',
        "the chain shares a screw with another chain",
        None,
    ),
    "the screw has room": (
        STARS["a screw that accepts three wires"][0],
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]',
        "the screw has room for its wires, so no wire moves",
        None,
    ),
    "the rows name the screw for every wire": (
        STARS["rows that name the screw"][0],
        '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1"]',
        "no wire from this screw to a device can move",
        None,
    ),
    "no such screw": (
        THREE,
        '"SS9:2" = ["R1:A1", "R2:A1"]',
        "nothing in the drawing matches this entry",
        ("R1:A1", "R2:A1", "R3:A1"),
    ),
}


@pytest.mark.parametrize("name", STALE)
def test_a_lock_entry_the_build_cannot_follow_is_a_warning(tmp_path: Path, name: str) -> None:
    text, entry, label, made = STALE[name]
    lock, built = locked(tmp_path, text, entry)
    key = entry.split(" = ")[0].strip('"')
    ((found_label, line, level, hint),) = stale(built)
    assert (found_label, line, level) == (label, 2, "warning")
    chains = {str(c.screw): c for c in built.chains}
    if key in chains:
        assert chains[key].origin == "stale"
        assert hint == (
            f"the wires go from {key} to {', '.join(map(str, chains[key].path))} instead. "
            "`ferrule lock` writes that chain in place of this entry. Then change the wires in the "
            "panel to match. If you want another order, write these screws in your order in this "
            "entry"
        )
    elif text == SHARED:
        assert hint == SHARES_HINT
    elif key == "SS9:2":
        assert hint == (
            "if the chain starts at another screw, write that screw in place of SS9:2 before you "
            "run `ferrule lock`. Otherwise "
            "`ferrule lock` deletes this entry"
        )
    else:
        assert hint == (
            "each wire of this screw runs as the rows draw it, and `ferrule lock` deletes this "
            "entry"
        )
    # The build chains the wires as if the lock had no entry.
    lock.unlink()
    _, plain = build_any(tmp_path, text)
    assert [(c.screw, c.path) for c in built.chains] == [(c.screw, c.path) for c in plain.chains]
    assert built.wires == plain.wires
    assert next((printed(c.path) for c in built.chains if str(c.screw) == "SS1:14"), None) == made
    # The build changes no entry. `ferrule lock` writes the chains of the drawing.
    lock.write_text(f"[chains]\n{entry}\n", encoding="utf-8")
    assert built.draft and ferrule.write_lock(built)
    assert printed(read_lock(lock).chains) == {
        str(c.screw): tuple(map(str, c.path)) for c in built.chains
    }
    again = ferrule.build(ferrule.record(built.file or ""))
    assert again.wires == built.wires
    assert stale(again) == [] and not again.draft


@pytest.mark.parametrize(
    "entry",
    [
        '"SS1:14" = "R1:A1 R2:A1"',
        '"SS1:14" = []',
        '"SS1:14" = ["R1:A1", "R1:A1"]',
        '"SS1" = ["R1:A1"]',
    ],
)
def test_a_chain_entry_that_is_not_a_list_of_screws(tmp_path: Path, entry: str) -> None:
    lock, built = locked(tmp_path, THREE, entry)
    (found,) = [f for f in built.findings if f.code == "lock-value"]
    assert (found.where.line, found.level) == (2, "error")
    assert read_lock(lock).ok is False
    # The build chains the wires by the rows.
    assert on_screws(built) == FORWARD


def test_a_chain_entry_that_lists_a_screw_twice(tmp_path: Path) -> None:
    _, built = locked(tmp_path, THREE, '"SS1:14" = ["R1:A1", "R2:A1", "R1:A1"]')
    (found,) = [f for f in built.findings if f.code == "lock-value"]
    assert (found.frames[0].label, found.hint) == ("lists R1:A1 twice", "name each screw once")


def test_an_entry_never_takes_the_chain_of_another_screw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Follow an entry only if the chain of every other full screw stays as it is without it.

    The rules make a chain for SS1:14 in every drawing that the tests know of, when an entry
    for it fits. So this test makes the rules give SS1:14 no chain. SS2:14 then gets its chain,
    and the entry for SS1:14 must not take it away.
    """
    texts: dict[int, str] = {}
    options, plan = chain_module._options, chain_module._plan

    def record(hub, nodes, on, screws, known):  # noqa: ANN001, ANN202
        texts[hub] = nodes[hub].text
        return options(hub, nodes, on, screws, known)

    def no_plan_for_ss1(found, on, screws):  # noqa: ANN001, ANN202
        return None if texts[found.hub] == "SS1:14" else plan(found, on, screws)

    monkeypatch.setattr(chain_module, "_options", record)
    monkeypatch.setattr(chain_module, "_plan", no_plan_for_ss1)
    _, plain = build_any(tmp_path, SHARED)
    assert [str(c.screw) for c in plain.chains] == ["SS2:14"]
    _, built = locked(tmp_path, SHARED, '"SS1:14" = ["R1:A1", "R2:A1", "R3:A1", "SS2:14"]')
    assert built.chains == plain.chains
    assert built.wires == plain.wires
    assert stale(built) == [
        (
            "the chain shares a screw with another chain",
            2,
            "warning",
            SHARES_HINT,
        )
    ]


def test_a_person_can_choose_another_order_as_the_hint_says(tmp_path: Path) -> None:
    text, entry, _, made = STALE["a device joined the chain"]
    lock, built = locked(tmp_path, text, entry)
    assert made is not None and ferrule.write_lock(built)
    order = lock_entry("SS1:14", made[::-1])
    written = lock.read_text(encoding="utf-8")
    lock.write_text(written.replace(lock_entry("SS1:14", made), order), encoding="utf-8")
    again = ferrule.build(ferrule.record(built.file or ""))
    assert printed([(c.path, c.origin) for c in again.chains]) == [(made[::-1], "lock")]
    assert stale(again) == [] and not again.draft


def test_the_unlock_command_deletes_a_chain(tmp_path: Path) -> None:
    text, entry, *_ = STALE["the screw has room"]
    lock, built = locked(tmp_path, text, entry)
    assert main(["unlock", str(built.file), "--table", "chains", "SS1:14"]) == 0
    assert "SS1:14" not in lock.read_text(encoding="utf-8")
    assert stale(ferrule.build(ferrule.record(built.file or ""))) == []


@pytest.mark.parametrize(
    ("chain", "label"),
    [
        ('["R1:A1", "R2:A1", "R3:A1"]', None),
        (
            '["R1:A1", "R2:A1", "R3:A1", "R4:A1"]',
            "the entry does not list the devices of the chain",
        ),
    ],
)
def test_an_inline_table_of_chains(tmp_path: Path, chain: str, label: str | None) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f'chains = {{"SS1:14" = {chain}}}\n', encoding="utf-8")
    _, built = build_any(tmp_path, REVERSED)
    if label is None:
        assert printed([(c.path, c.origin) for c in built.chains]) == [
            (("R1:A1", "R2:A1", "R3:A1"), "lock")
        ]
        assert sorted(on_screws(built)) == sorted(FORWARD)
        assert stale(built) == []
    else:
        # The warning points at the line of the table.
        assert [(found[0], found[1]) for found in stale(built)] == [(label, 1)]
        assert [c.origin for c in built.chains] == ["stale"]


def test_the_lock_command_counts_the_new_chains(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(THREE, encoding="utf-8")
    assert main(["lock", str(path)]) == 0
    assert ", 1 new chain." in capsys.readouterr().out
    # A screw that accepts three wires needs no chain.
    path.write_text(STALE["the screw has room"][0], encoding="utf-8")
    assert main(["lock", str(path)]) == 0
    assert "1 deleted chain." in capsys.readouterr().out
