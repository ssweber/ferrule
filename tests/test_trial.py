"""The current of a pole in random drawings, against a trial of every state of the contacts.

Every rating and draw in these drawings is made up. `Trial` closes every set
of contacts that shorts nothing, and it reads no code of ferrule. The build
may give a pole more current than the trial finds. It may never give less,
and never more than all loads draw together. Each error must be true in one
state of the trial. test_returning.py has a trial for the loads of an output
card.
"""

from __future__ import annotations

import cmath
import itertools
import math
import random
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property

import pytest
from crossed import HYPOTHESIS
from test_rated import build, drawing

from ferrule.built import BuiltProject

THIRD = cmath.rect(1, math.radians(120))
# The rails of each supply, with their potentials.
SUPPLIES: dict[str, dict[str, complex]] = {
    "three-phase": {"L1": 1, "L2": THIRD.conjugate(), "L3": THIRD},
    "wye": {"X1": 1, "X2": THIRD.conjugate(), "X3": THIRD, "X0": 0},
    "split phase": {"Y1": 1, "Y2": -1, "Y0": 0},
    "DC": {"P": 1, "N": 0},
    "generator": {"U1": 1, "U2": THIRD.conjugate(), "U3": THIRD},
    "drive": {'V1["4"]': 1, 'V1["5"]': THIRD.conjugate(), 'V1["6"]': THIRD},
}
RATED = 10
# Two contactors of a reversing starter can both put the middle line on a motor. The build then
# may take the motor as in phase with a load on two lines, which is 30° off.
CLOSE = 1 / math.cos(math.radians(15)) + 1e-6
# The pins of each pole of each kind of part. A "Breaker" has up to three poles.
PINS = {
    "ControlRelay": ("13 14", "23 24", "31 32"),
    "Fuse": ("1 2",),
    "Breaker": ("1 2", "3 4", "5 6"),
    "LimitSwitch": ("13 14",),
    "FloatSwitch": ("1 4", "1 2"),
    "ThreePole": ("1 2", "3 4", "5 6"),
    "Selector": ("13 14", "23 24", "33 34", "43 44", "53 54", "63 64"),
}
POSITIONS = ("HAND", "OFF", "AUTO")
# The states of each timer: whether its instant contacts stand as with the coil on, and whether its
# timed ones do. The states are off, on for longer than the delay, and timing.
STATES = {
    "on": ((False, False), (True, True), (True, False)),
    "off": ((False, False), (True, True), (False, True)),
}
TIMERS = ("TimerRelay", "TimerBlock")
# The last digits of the pins of each kind of contact, and the pins of a contactor's poles.
DIGITS = {"instant NC": "12", "instant NO": "34", "timed NC": "56", "timed NO": "78"}
MAIN = ("1L1 2T1", "3L2 4T2", "5L3 6T3")

Pole = tuple[str, str]
"""The two points that a pole is between."""


@dataclass(frozen=True)
class Part:
    """A part with its poles.

    The poles of a "FloatSwitch" are the two throws of one contact. Those of
    a "ControlRelay" are two NO contacts and an NC contact. `closes` has the
    positions of a "Selector" that close each contact, such as "HAND_AUTO".

    A "TimerBlock" is a contactor with a timer block on it. For it and for a
    "TimerRelay", `closes` has the kind of each contact, such as "timed NC",
    or "main" for a pole of the contactor. `delay` is "on" or "off".
    """

    tag: str
    kind: str
    poles: tuple[Pole, ...]
    rated: bool = False
    closes: tuple[str, ...] = ()
    delay: str = ""

    @property
    def guard(self) -> bool:
        """Whether the part is a fuse or a breaker, which is closed until it trips."""
        return self.kind in ("Fuse", "Breaker")

    @property
    def positions(self) -> list[tuple[Pole, ...]]:
        """The poles that are closed in each position of a contact. Poles of one side close together."""
        if self.kind == "FloatSwitch":
            return [(x,) for x in self.poles]
        if self.kind == "ControlRelay":
            return [self.poles[2:], self.poles[:2]]
        if self.kind == "Selector":
            each = list(zip(self.poles, self.closes, strict=True))
            return [tuple(x for x, names in each if spot in names) for spot in POSITIONS]
        if self.kind in TIMERS:
            each = list(zip(self.poles, self.closes, strict=True))
            return [
                tuple(x for x, what in each if on["timed" in what] != what.endswith("NC"))
                for on in STATES[self.delay]
            ]
        return [(), self.poles]

    def timer(self) -> tuple[str, dict[str, str]]:
        """Return the declaration of a timer, and the point of each pin."""
        pins: dict[str, str] = {}
        lists: dict[str, list[str]] = {"main": [], "instant": [], "timed": []}
        for pole, what in zip(self.poles, self.closes, strict=True):
            family, _, side = what.partition(" ")
            place = len(lists[family])
            if family == "main":
                a, b = MAIN[place].split()
            else:
                a, b = (f"{place + (5 if family == 'timed' else 1)}{x}" for x in DIGITS[what])
            lists[family].append(f'"{a}..{b}": "{side}"')
            pins |= {a: pole[0], b: pole[1]}
        instant, timed = (
            f"{{{', '.join(lists[x])}}}" if lists[x] else None for x in ("instant", "timed")
        )
        delay = f'{self.delay}_delay="5 s"' + (f", timed={timed}" if timed else "")
        if self.kind == "TimerRelay":
            return f'TimerRelay("{self.tag}", {delay}, contacts={instant})', pins
        return f'Contactor("{self.tag}", aux={instant}).mount(TimerBlock({delay}))', pins


@dataclass(frozen=True)
class Panel:
    """A drawing: its supplies, its parts, and the points and amps of each load.

    When "drive" is one of the supplies, the first load is the input of the
    drive.
    """

    supplies: tuple[str, ...]
    parts: tuple[Part, ...]
    loads: tuple[tuple[tuple[str, ...], float], ...]

    def text(self) -> str:
        devices, rows = ['TC = Strip("TC", T=Terminals(99))'], []
        if "generator" in self.supplies:
            devices.append('U1, U2, U3 = Rail.supply("U1", "U2", "U3", volts="480vac")')
        for part in self.parts:
            if part.kind in TIMERS:
                declared, pins = part.timer()
                devices.append(f"{part.tag} = {declared}")
                rows.append(_pinned(part.tag, pins))
                continue
            options = f", poles={len(part.poles)}" if part.kind == "Breaker" else ""
            options += ', contacts="NO NO NC"' if part.kind == "ControlRelay" else ""
            options += f", amps={RATED}" if part.guard or part.rated else ""
            if part.closes:
                spots, contacts = " ".join(POSITIONS), " ".join(part.closes)
                options += f', positions="{spots}", contacts="{contacts}"'
            devices.append(f'{part.tag} = {part.kind}("{part.tag}"{options})')
            pins = {}
            for names, two in zip(PINS[part.kind], part.poles, strict=False):
                pins |= dict(zip(names.split(), two, strict=True))
            rows.append(_pinned(part.tag, pins))
        for i, (ends, amps) in enumerate(self.loads, 1):
            if i == 1 and "drive" in self.supplies:
                devices.append(f'V1 = Inverter("V1", fla={amps}, volts_out="460vac")')
                rows.append(_pinned("V1", dict(zip("123", ends, strict=True))))
                continue
            kind = ("Frame", "Heater", "Heater3")[len(ends) - 1]
            devices.append(f'H{i} = {kind}("H{i}", fla={amps})')
            names = "P" if len(ends) == 1 else "123"[: len(ends)]
            rows.append(_pinned(f"H{i}", dict(zip(names, ends, strict=True))))
        return drawing("\n".join(devices), "\n".join(rows))


def _pinned(tag: str, pins: dict[str, str]) -> str:
    each = ", ".join(f'"{pin}": {point}' for pin, point in pins.items())
    return f"{tag}.pin({{{each}}})"


def panel(seed: int) -> Panel:
    """Return the random drawing *seed*: fuses in the lines, then contacts and more fuses, then loads."""
    pick = random.Random(seed)
    supply = pick.choice(["DC", "split phase", "three-phase", "wye"])
    rails = list(SUPPLIES[supply])
    lines = [x for x in rails if SUPPLIES[supply][x]]
    free = (f"TC[{n}]" for n in itertools.count(1))
    parts: list[Part] = []
    if len(lines) > 1 and pick.random() < 0.4:
        parts.append(Part("F1", "Breaker", tuple((x, next(free)) for x in lines)))
    else:
        for i, rail in enumerate(lines, 1):
            if pick.random() < 0.8:
                parts.append(Part(f"F{i}", "Fuse", ((rail, next(free)),)))
    if len(lines) < len(rails) and pick.random() < 0.4:
        parts.append(Part("F7", "Fuse", ((rails[-1], next(free)),)))
    fused = dict(pole for part in parts for pole in part.poles)
    fed = [fused.get(x, x) for x in rails]
    after: list[str] = []

    def onto() -> str:
        """Return a new point, or one that another part already leads to."""
        return pick.choice(after) if after and pick.random() < 0.4 else next(free)

    for i in range(1, pick.choice([0, 1, 2, 2, 3, 3]) + 1):
        kind = pick.choice(["LimitSwitch", "LimitSwitch", "FloatSwitch", "ThreePole", "ThreePole"])
        pool = fed + after
        rated = False
        if kind == "LimitSwitch":
            poles = [(pick.choice(pool), onto())]
        elif kind == "FloatSwitch":
            common = pick.choice(pool)
            poles = [(common, onto()), (common, onto())]
        else:
            rated = pick.random() < 0.4
            starts = pick.sample(fed if pick.random() < 0.7 else pool, min(3, len(fed)))
            # A second contactor often leads to the terminals of the first one.
            again = len(after) >= len(starts) and pick.random() < 0.5
            ends = pick.sample(after, len(starts)) if again else [next(free) for _ in starts]
            poles = list(zip(starts, ends, strict=True))
        if any(a == b for a, b in poles):
            continue
        parts.append(Part(f"K{i}", kind, tuple(poles), rated))
        after = list(dict.fromkeys([*after, *(b for _, b in poles)]))
    for tag in ("F8", "F9")[: pick.choice([0, 0, 1, 2])]:
        parts.append(Part(tag, "Fuse", ((pick.choice(fed + after), next(free)),)))
        after.append(parts[-1].poles[0][1])
    # A load on a rail may stand across the fuse of that rail.
    places = [*fed, *after, *after, pick.choice(rails)]
    loads: list[tuple[tuple[str, ...], float]] = []
    for _ in range(pick.randint(1, 4)):
        count = pick.choices([1, 2, 3], [1, 12, 9])[0]
        ends = tuple(pick.choice(places) for _ in range(count))
        loads.append((ends, pick.choice([3, 4, 5, 6, 7, 9, 12])))
    return Panel((supply,), tuple(parts), tuple(loads))


def lever(seed: int) -> Panel:
    """Return `panel(seed)` with the contacts of one selector switch in the place of its switches."""
    drawn, pick = panel(seed), random.Random(seed)
    switches = [x for x in drawn.parts if x.kind in ("LimitSwitch", "FloatSwitch")]
    poles = tuple(pole for x in switches for pole in x.poles)
    if not poles:
        return drawn
    some = [*POSITIONS, "HAND_OFF", "OFF_AUTO", "HAND_AUTO"]
    one = Part("SS1", "Selector", poles, closes=tuple(pick.choice(some) for _ in poles))
    others = tuple(x for x in drawn.parts if x not in switches)
    return Panel(drawn.supplies, (*others, one), drawn.loads)


def timer(seed: int) -> Panel:
    """Return `panel(seed)` with the contacts of one timer in the place of its switches.

    The timer is a relay, or a block on a contactor. The contactor may have
    the poles of one of the contactors of `panel(seed)`.
    """
    drawn, pick = panel(seed), random.Random(seed)
    gone = [x for x in drawn.parts if x.kind in ("LimitSwitch", "FloatSwitch")]
    poles = [(pole, pick.choice([*DIGITS])) for x in gone for pole in x.poles]
    kind = pick.choice(TIMERS)
    if kind == "TimerBlock":
        for x in [x for x in drawn.parts if x.kind == "ThreePole" and not x.rated][:1]:
            gone.append(x)
            poles += [(pole, "main") for pole in x.poles]
    if not poles:
        return drawn
    closes = tuple(what for _, what in poles)
    delay = pick.choice([*STATES])
    one = Part("TR1", kind, tuple(pole for pole, _ in poles), closes=closes, delay=delay)
    return Panel(drawn.supplies, (*(x for x in drawn.parts if x not in gone), one), drawn.loads)


def plant(seed: int) -> Panel:
    """Return the random drawing *seed* of ordinary branches behind one main breaker.

    A branch is a motor, a reversing starter with a brake, a bank of heaters
    in delta, loads on the contacts of one relay, a drive with a bypass, or a
    load that a transfer switch puts on a generator.
    """
    pick = random.Random(seed)
    free = (f"TC[{n}]" for n in itertools.count(1))
    tags = itertools.count(1)
    parts: list[Part] = []
    loads: list[tuple[tuple[str, ...], float]] = []

    def through(kind: str, starts: Iterable[str], ends: Iterable[str] = ()) -> tuple[str, ...]:
        """Add a part from *starts* to *ends*, or else to new points. Return the points that it leads to."""
        starts = tuple(starts)
        ends = tuple(ends) or tuple(next(free) for _ in starts)
        tag = f"{'F' if kind == 'Breaker' else 'K'}{next(tags)}"
        parts.append(Part(tag, kind, tuple(zip(starts, ends, strict=True))))
        return ends

    def load(*ends: str) -> None:
        loads.append((ends, pick.choice([3, 4, 5, 6, 7, 9, 12])))

    def maybe(kind: str, at: tuple[str, ...], chance: float) -> tuple[str, ...]:
        return through(kind, at) if pick.random() < chance else at

    bus = maybe("ThreePole", maybe("Breaker", ("L1", "L2", "L3"), 0.8), 0.5)
    some = ["motor", "reversing", "heaters", "relay", "drive", "transfer"]
    kinds = pick.sample(some, 2) + pick.choices(["motor", "heaters"], k=pick.randint(0, 1))
    for kind in sorted(kinds, key=lambda x: x != "drive"):
        at = maybe("Breaker", bus, 0.6)
        if kind == "motor":
            load(*through("ThreePole", at))
        elif kind == "reversing":
            motor = through("ThreePole", at)
            through("ThreePole", at[::-1], motor)
            load(*motor)
            if pick.random() < 0.4:
                load(*motor[:2])
        elif kind == "heaters":
            a, b, c = through("ThreePole", at)
            for ends in ((a, b), (b, c), (c, a))[: pick.randint(2, 3)]:
                load(*ends)
        elif kind == "relay":
            for end in through("ControlRelay", [at[0]] * 3):
                load(end, at[1])
        elif kind == "drive":
            load(*maybe("ThreePole", at, 0.5))
            motor = through("ThreePole", at)
            through("ThreePole", SUPPLIES["drive"], motor)
            load(*motor)
        else:
            motor = through("ThreePole", at)
            other = through("Breaker", SUPPLIES["generator"])
            through("ThreePole", other, motor)
            load(*motor)
            if pick.random() < 0.5:
                load(*other[:2])
    named = {"drive": "drive", "transfer": "generator"}
    return Panel(
        ("three-phase", *(named[x] for x in kinds if x in named)), tuple(parts), tuple(loads)
    )


def reached(start: str, poles: Iterable[Pole], stops: Iterable[str] = ()) -> set[str]:
    """Return the points that *poles* join to *start*. No path goes on past a point of *stops*."""
    links: dict[str, list[str]] = defaultdict(list)
    for a, b in poles:
        links[a].append(b)
        links[b].append(a)
    joined, stops, queue = {start}, set(stops), [start]
    for at in queue:
        if at in stops:
            continue
        new = [x for x in links[at] if x not in joined]
        joined.update(new)
        queue += new
    return joined


@dataclass(frozen=True)
class Flow:
    """The current of a pole in one state.

    `line` is the current when all loads but those of one direction are off.
    `alone` is False when another path leads to the same loads. The currents
    are then those that the pole carries once that path opens. `load` is the
    largest current of one load.
    """

    amps: float
    line: float
    alone: bool
    load: float


class Trial:
    """The currents of *panel* in every state that shorts nothing."""

    def __init__(self, panel: Panel) -> None:
        self.panel = panel
        # Each line, with its potential and with the supply that it is in.
        self.volts = {x: v for name in panel.supplies for x, v in SUPPLIES[name].items()}
        self.supply = {x: name for name in panel.supplies for x in SUPPLIES[name]}

    def _states(self, trips: bool) -> list[tuple[list[Pole], dict[str, str]]]:
        """Return the closed poles of each state, and the line that each joined point is on.

        With *trips*, also open each set of fuses and breakers. The poles of
        a breaker open together. The contacts short nothing with every fuse
        closed either.
        """
        each: list[list[tuple[Pole, ...]]] = []
        for x in self.panel.parts:
            each.append(([(), x.poles] if trips else [x.poles]) if x.guard else x.positions)
        guards = [pole for x in self.panel.parts if x.guard for pole in x.poles]
        states = []
        for some in itertools.product(*each):
            closed = [pole for poles in some for pole in poles]
            on = self._lines(closed)
            if on is not None and self._lines([*closed, *guards]) is not None:
                states.append((closed, on))
        return states

    def _lines(self, closed: list[Pole]) -> dict[str, str] | None:
        """Return the line that each joined point is on, or None when *closed* shorts two lines."""
        on: dict[str, str] = {}
        for rail in self.volts:
            joined = reached(rail, closed)
            if joined & on.keys():
                return None
            on |= dict.fromkeys(joined, rail)
        return on

    @cached_property
    def states(self) -> list[tuple[list[Pole], dict[str, str]]]:
        return self._states(trips=False)

    @cached_property
    def tripped(self) -> list[tuple[list[Pole], dict[str, str]]]:
        return self._states(trips=True)

    def away(self, line: str, on: set[str]) -> complex | None:
        """Return the current in *line* of a load on the lines *on* that draws 1 A, or None.

        A load on two lines and the neutral is two loads of 1 A, each on one
        line and the neutral.
        """
        volts = self.volts
        if len(on) == 3 and 0 in (volts[x] for x in on):
            return volts[line] or -sum(volts[x] for x in on)
        if len(on) == 1:
            # A load with one wired lead returns on a path that the drawing doesn't show.
            others = [x for x in volts if x != line]
            if len(others) > 1:
                return None
            on = {line, *others}
        way = volts[line] - sum(volts[x] for x in on) / len(on)
        return way / abs(way)

    def flows(self, pole: Pole, trips: bool = False) -> Iterator[Flow]:
        """Yield the current of *pole* in each state in which a line feeds one of its sides."""
        a, b = pole
        for closed, on in self.tripped if trips else self.states:
            # Two poles may be between the same two points, so compare the poles and not the points.
            others = [x for x in closed if x is not pole]
            if len(others) == len(closed):
                continue
            for near, far in ((a, b), (b, a)):
                if far in self.volts or not reached(near, others, {far}) & self.volts.keys():
                    continue
                past = reached(far, others, {*self.volts, near})
                beyond = past - {*self.volts, near}
                line = on[far]
                total, unknown, single = 0j, 0.0, 0.0
                ways: dict[complex, float] = defaultdict(float)
                for ends, amps in self.panel.loads:
                    # No current flows from one supply to another.
                    lines = {on[x] for x in ends if x in on}
                    lines = {x for x in lines if self.supply[x] == self.supply[line]}
                    leads = [x for x in ends if on.get(x) == line]
                    part = sum(x in beyond for x in leads) / max(len(leads), 1)
                    if not part or len(lines) < 2 and len(ends) > 1:
                        continue
                    single = max(single, amps * part)
                    way = self.away(line, lines)
                    if way is None:
                        unknown += amps
                        continue
                    total += amps * part * way
                    ways[complex(round(way.real, 6), round(way.imag, 6))] += amps * part
                line_amps = max((abs(way) * x for way, x in ways.items()), default=0.0)
                yield Flow(abs(total) + unknown, line_amps + unknown, past == beyond, single)


def said(built: BuiltProject) -> dict[str, tuple[str, float]]:
    """Return the level and the current of the finding on each part. An error gives its sure current."""
    found = {}
    for f in built.findings:
        if f.code in ("protection-current", "pole-current"):
            alone = re.search(r"carries (\S+) A for .* alone", f.hint)
            amps = alone or re.search(r"(\S+) A for", f.message)
            assert amps is not None, f.message
            found[f.message.split()[0]] = (f.level, float(amps[1]))
    return found


def faults(drawn: Panel, ordinary: bool = False) -> tuple[list[str], int]:
    """Return what the build gets wrong in *drawn*, and how many poles it gives too much current.

    In an *ordinary* drawing with no relay, no current may be over `CLOSE`
    times the one of the trial. In every ordinary drawing, a load that alone
    is over the rating must be an error. Every error there must be true with
    each fuse and breaker closed.
    """
    built, tried = build(drawn.text()), Trial(drawn)
    levels = said(built)
    guards = {x.device: x.poles for x in built.protections}
    every = sum(amps for _, amps in drawn.loads)
    exact = ordinary and all(x.kind != "ControlRelay" for x in drawn.parts)
    wrong: list[str] = []
    high = 0
    for part in drawn.parts:
        if not part.guard and not part.rated:
            continue
        # The build can't tell how two poles between the same points share the current.
        parallel = len({frozenset(x) for x in part.poles}) < len(part.poles)
        worst = 0.0
        for i, pole in enumerate(part.poles):
            most = max((max(x.amps, x.line) for x in tried.flows(pole)), default=0.0)
            worst = max(worst, most)
            if part.guard:
                amps = guards[part.tag][i].amps
                high += amps > most + 1e-6
                if amps < most - 1e-6:
                    wrong.append(f"too low: {part.tag}, pole {i} gets {amps:g} A of {most:g} A")
                limit = CLOSE * most if exact else every
                if amps > limit + 1e-6:
                    wrong.append(f"too high: {part.tag}, pole {i} gets {amps:g} A of {limit:g} A")
        level, amps = levels.get(part.tag, (None, 0.0))
        least = 0.8 * RATED if part.guard else RATED
        if level is None and worst > least + 1e-6 and not parallel:
            wrong.append(f"no finding: {part.tag} carries {worst:g} A")
        flows = (x for pole in part.poles for x in tried.flows(pole, trips=not ordinary))
        if ordinary and level != "error":
            single = max((x.load for x in flows if x.alone), default=0.0)
            if single > RATED:
                wrong.append(f"no error: {part.tag} carries {single:g} A for one load")
        elif level == "error":
            most = max((x.amps for x in flows if x.alone), default=0.0)
            if not RATED < amps <= most + 1e-4:
                wrong.append(f"false error: {part.tag} gets {amps:g} A, and carries {most:g} A")
    return wrong, high


# The last ones are drawings for which the build once gave a pole too little current, a false
# error or no finding.
FIXED = (*range(30), 40, 84, 88, 94, 117, 120, 145, 149, 162, 170, 422, 1385)
# In these, the build once gave an error that is true only with a changeover open on all sides.
OPEN_PANELS = (120, 477, 576, 657, 948)
OPEN_LEVERS = (95, 576, 3156)
# In these, the build once gave an error for a state that the timer never has.
WRONG_TIMERS = (621, 669, 679, 746, 864, 1013, 1026, 1123, 1920)
MANY = 3000
SHARDS = 12


def test_a_fixed_set_of_panels_agrees_with_a_trial_of_every_state() -> None:
    high = []
    for seed in FIXED:
        wrong, count = faults(panel(seed))
        assert not wrong, f"seed {seed}\n{panel(seed).text()}"
        high += [seed] if count else []
    # These currents are too high, because the build finds a state of the contacts for each load
    # alone.
    assert len(high) == 16


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_panels_agree_with_a_trial_of_every_state(shard: int) -> None:
    for seed in range(shard, MANY, SHARDS):
        wrong, _ = faults(panel(seed))
        assert not wrong, f"seed {seed}\n{panel(seed).text()}"


def test_a_fixed_set_of_selector_switches_agrees_with_the_trial() -> None:
    for seed in range(20):
        wrong, _ = faults(lever(seed))
        assert not wrong, f"seed {seed}\n{lever(seed).text()}"


@pytest.mark.parametrize("seed", OPEN_PANELS)
def test_no_error_rests_on_a_changeover_that_is_open_on_all_sides(seed: int) -> None:
    assert faults(panel(seed))[0] == []


@pytest.mark.parametrize("seed", OPEN_LEVERS)
def test_no_error_rests_on_a_selector_switch_between_its_positions(seed: int) -> None:
    assert faults(lever(seed))[0] == []


KEPT = (("X2", "TC[2]"), ("X2", "TC[3]"))


def kept_on(part: Part, amps: float = 6) -> Panel:
    """Return a drawing with a fuse in the neutral, a load on X1, and two loads on X2 behind *part*.

    The poles of *part* are `KEPT`. Each load behind it draws *amps*.
    """
    fuse = Part("F1", "Fuse", (("X0", "TC[1]"),))
    loads = ((("X1", "TC[1]"), 10.5), (("TC[2]", "TC[1]"), amps), (("TC[3]", "TC[1]"), amps))
    return Panel(("wye",), (fuse, part), loads)


@pytest.mark.parametrize(
    ("kind", "closes", "level"),
    [
        ("FloatSwitch", (), "warning"),
        ("Selector", ("HAND_OFF", "AUTO"), "warning"),
        # In OFF both contacts are open, and the neutral carries 10.5 A.
        ("Selector", ("HAND", "AUTO"), "error"),
    ],
)
def test_the_trial_finds_a_load_that_a_changeover_keeps_on(
    kind: str, closes: tuple[str, ...], level: str
) -> None:
    drawn = kept_on(Part("SS1", kind, KEPT, closes=closes))
    assert faults(drawn)[0] == []
    assert said(build(drawn.text()))["F1"][0] == level


@pytest.mark.parametrize("kind", TIMERS)
@pytest.mark.parametrize(
    ("delay", "closes", "amps", "level"),
    [
        # One of the two contacts is always closed, so the neutral carries 9.4 A at most.
        ("on", ("instant NO", "timed NC"), 3, "warning"),
        ("off", ("instant NC", "timed NO"), 3, "warning"),
        # Both are closed while the timer is timing. The neutral then carries 11.3 A.
        ("on", ("instant NO", "timed NC"), 6, "error"),
        ("off", ("instant NC", "timed NO"), 6, "error"),
        # Both are open while the timer is timing. The neutral then carries 10.5 A.
        ("on", ("instant NC", "timed NO"), 3, "error"),
        ("off", ("instant NO", "timed NC"), 3, "error"),
    ],
)
def test_the_trial_finds_a_load_that_a_timer_keeps_on(
    delay: str, closes: tuple[str, ...], amps: float, level: str, kind: str
) -> None:
    drawn = kept_on(Part("TR1", kind, KEPT, closes=closes, delay=delay), amps)
    assert faults(drawn)[0] == []
    assert said(build(drawn.text()))["F1"][0] == level


def test_a_fixed_set_of_timers_agrees_with_the_trial() -> None:
    for seed in (*range(20), *WRONG_TIMERS):
        wrong, _ = faults(timer(seed))
        assert not wrong, f"seed {seed}\n{timer(seed).text()}"


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_timers_agree_with_the_trial(shard: int) -> None:
    for seed in range(shard, 1200, SHARDS):
        wrong, _ = faults(timer(seed))
        assert not wrong, f"seed {seed}\n{timer(seed).text()}"


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_selector_switches_agree_with_the_trial(shard: int) -> None:
    for seed in range(shard, 1200, SHARDS):
        wrong, _ = faults(lever(seed))
        assert not wrong, f"seed {seed}\n{lever(seed).text()}"


def test_a_fixed_set_of_ordinary_panels_agrees_with_the_trial() -> None:
    for seed in range(20):
        wrong, _ = faults(plant(seed), ordinary=True)
        assert not wrong, f"seed {seed}\n{plant(seed).text()}"


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_ordinary_panels_agree_with_the_trial(shard: int) -> None:
    for seed in range(shard, 1200, SHARDS):
        wrong, _ = faults(plant(seed), ordinary=True)
        assert not wrong, f"seed {seed}\n{plant(seed).text()}"


def wide(count: int, reversing: bool) -> Panel:
    """Return a drawing with *count* reversing motors, or loads on the two throws of *count* contacts."""
    free = (f"TC[{n}]" for n in itertools.count(1))
    parts: list[Part] = []
    loads: list[tuple[tuple[str, ...], float]] = []
    if reversing:
        bus = [next(free) for _ in range(3)]
        parts.append(Part("F1", "Breaker", tuple(zip(("L1", "L2", "L3"), bus, strict=True))))
        for i in range(count):
            motor = tuple(next(free) for _ in range(3))
            parts.append(Part(f"KF{i}", "ThreePole", tuple(zip(bus, motor, strict=True))))
            parts.append(Part(f"KR{i}", "ThreePole", tuple(zip(bus[::-1], motor, strict=True))))
            loads.append((motor, 2))
        return Panel(("three-phase",), tuple(parts), tuple(loads))
    parts.append(Part("F1", "Fuse", (("P", "TC[99]"),)))
    for i in range(count):
        throws = [next(free), next(free)]
        parts.append(Part(f"K{i}", "FloatSwitch", tuple(("TC[99]", x) for x in throws)))
        loads += [((x, "N"), 1) for x in throws]
    return Panel(("DC",), tuple(parts), tuple(loads))


@pytest.mark.parametrize("reversing", [True, False], ids=["reversing motors", "throws"])
@pytest.mark.parametrize("count", [9, 14])
def test_a_wide_panel_counts_each_load_once(count: int, reversing: bool) -> None:
    drawn = wide(count, reversing)
    # All motors run at once, each in one direction, so the sum is the current. One throw of each
    # contact is closed, so the sum is twice the current there.
    every = sum(amps for _, amps in drawn.loads)
    for pole in build(drawn.text()).protections[0].poles:
        assert pole.amps == pytest.approx(every)
