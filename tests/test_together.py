"""The most current that one position of the contacts gives, in random panels and in large ones.

`Wired.most()` closes the contacts in every position of the relays and of the selector switch, and
it reads no code of ferrule. Every rating and draw in these drawings is made up.
"""

from __future__ import annotations

import cmath
import itertools
import math
import random
import re
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from crossed import HYPOTHESIS

import ferrule
from ferrule import together
from ferrule.built import BuiltProject

THIRD = cmath.rect(1, math.radians(120))
# The rails that a load can return to, with their potentials. The line that feeds the panel has 1.
RETURNS = {"DC": {"M": 0}, "AC": {"N": 0, "L2": THIRD.conjugate(), "L3": THIRD}}
HEAD = {
    "DC": """PE = Rail.earth("PE")
with Location("Panel"):
    PS1 = PowerSupply("PS1", volts_out="24vdc", amps=RATED).pin(Earth, PE).spare("L", "N")
P, M = PS1.pos("P"), PS1.neg("M")
""",
    "AC": 'P, L2, L3, N = Rail.supply("P", "L2", "L3", neutral="N", volts="208Y/120vac")\n',
}
SWITCH = ("HAND", "OFF", "AUTO", "HAND_AUTO", "OFF_AUTO")
SPOTS = ("HAND", "OFF", "AUTO")


@dataclass(frozen=True)
class Contact:
    """A contact between two points. `side` is "NO" or "NC", or the positions of the switch."""

    tag: str
    side: str
    ends: tuple[str, str]

    def closed(self, at: dict[str, str]) -> bool:
        return at[self.tag] in self.side.split("_")


@dataclass(frozen=True)
class Wired:
    """Contacts behind the fuse F1, whose load side is TC[1], and loads of some amps between two points."""

    supply: str
    contacts: tuple[Contact, ...]
    loads: tuple[tuple[str, str, float], ...]

    def text(self, rated: float = 1000) -> str:
        devices = ['TC = Strip("TC", T=Terminals(200))', f'F1 = Fuse("F1", amps={rated})']
        rows = ["with power(P):", "    with wire(F1): feed(TC[1])"]
        for tag in sorted({x.tag for x in self.contacts}):
            own = [x for x in self.contacts if x.tag == tag]
            sides = " ".join(x.side for x in own)
            pins = {}
            for i, x in enumerate(own, 1):
                digits = "12" if x.side == "NC" else "34"
                pins |= {f"{i}{digit}": end for digit, end in zip(digits, x.ends, strict=True)}
            if tag == "SS":
                spots = " ".join(SPOTS)
                devices.append(f'SS = Selector("SS", positions="{spots}", contacts="{sides}")')
            else:
                spare = '.spare("coil")'
                devices.append(f'{tag} = ControlRelay("{tag}", contacts="{sides}"){spare}')
            rows.append(f"{tag}.pin({{{', '.join(f'{k!r}: {v}' for k, v in pins.items())}}})")
        for i, (a, b, amps) in enumerate(self.loads, 1):
            devices.append(f'H{i} = Horn("H{i}", ma={amps * 1000:g})')
            rows.append(f"with power({a}, ret={b}): load(H{i})")
        head = f"from ferrule import *\nfrom ferrule.hardware.generic import *\n{HEAD[self.supply]}"
        lines = [*(f"    {x}" for x in devices), 'with Sheet("S"):', *(f"    {x}" for x in rows)]
        return head.replace("RATED", str(rated)) + "\n".join(['with Location("Main"):', *lines, ""])

    def positions(self) -> Iterator[dict[str, str]]:
        tags = sorted({x.tag for x in self.contacts})
        for spots in itertools.product(*(SPOTS if x == "SS" else ("NO", "NC") for x in tags)):
            yield dict(zip(tags, spots, strict=True))

    def most(self) -> float:
        """Return the most current of F1 in one position. Any of the loads may be off there."""
        found = 0.0
        for at in self.positions():
            closed = [x.ends for x in self.contacts if x.closed(at)]
            each = []
            for a, b, amps in self.loads:
                back = [x for x in RETURNS[self.supply] if b in reached(x, closed)]
                if back and a in reached("TC[1]", closed):
                    away = 1 - RETURNS[self.supply][back[0]]
                    each.append(amps * away / abs(away))
            # Loads on one supply pair are in phase, so the most is the sum of them all.
            ways = [*itertools.product((0, 1), repeat=len(each))] if self.supply == "AC" else []
            for some in [*ways, (1,) * len(each)]:
                found = max(found, abs(sum(itertools.compress(each, some))))
        return found


def reached(start: str, closed: list[tuple[str, str]]) -> set[str]:
    """Return the points that the contacts *closed* join to *start*."""
    found = {start}
    while more := {x for ends in closed if found & {*ends} for x in ends} - found:
        found |= more
    return found


def wired(seed: int, switched: bool = False) -> Wired:
    """Return random panel *seed*, with up to 10 contacts.

    A contact leads to a new point, which can have more contacts behind it, or to a point that
    another contact feeds too. In a *switched* panel, some loads share one more contact on their way
    back to a rail.
    """
    pick = random.Random(seed)
    supply = pick.choice(["DC", "DC", "AC"])
    tags = [f"K{i}" for i in range(1, pick.randint(2, 5))] + ["SS"] * (pick.random() < 0.3)
    points, contacts = ["TC[1]"], list[Contact]()
    for _ in range(pick.randint(2, 10)):
        tag, start = pick.choice(tags), pick.choice(points)
        side = pick.choice(SWITCH if tag == "SS" else ("NO", "NC"))
        others = [x for x in points[1:] if x != start]
        end = pick.choice(others) if others and pick.random() < 0.35 else f"TC[{len(points) + 1}]"
        points = list(dict.fromkeys([*points, end]))
        contacts.append(Contact(tag, side, (start, end)))
    returns = [*RETURNS[supply]]
    if switched:
        returns.append(f"TC[{len(points) + 1}]")
        contacts.append(Contact("K1", pick.choice(("NO", "NC")), (returns[0], returns[-1])))
    loads = [
        (pick.choice(points), pick.choice(returns), pick.choice([0.5, 1, 1, 1.3, 2, 3]))
        for _ in range(pick.randint(2, 6))
    ]
    return Wired(supply, tuple(contacts), tuple(loads))


def build(text: str) -> BuiltProject:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        path.write_text(text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))


def sums(built: BuiltProject) -> list[float]:
    """Return the current of the fuse F1, and the total of the supply when there is one."""
    (fuse,) = built.protections
    return [fuse.poles[0].amps, *(x.total for x in built.supplies)]


def about(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the level and the message of each finding about a current."""
    codes = ("supply-current", "protection-current")
    return [(x.level, x.message) for x in built.findings if x.code in codes]


def agrees(seed: int) -> None:
    panel = wired(seed)
    found, most = sums(build(panel.text())), panel.most()
    assert found == [pytest.approx(most, abs=1e-5)] * len(found), f"seed {seed}\n{panel.text()}"


def enough(panel: Wired) -> bool:
    """Ask that no sum is too low, or over that of all loads. Return whether one is too high."""
    found, most = sums(build(panel.text())), panel.most()
    assert min(found) >= most - 1e-5, panel.text()
    assert max(found) <= sum(amps for *_, amps in panel.loads) + 1e-5, panel.text()
    return max(found) > most + 1e-5


MANY, SHARDS = 3000, 12


def test_a_fixed_set_of_panels_agrees_with_a_trial_of_each_position() -> None:
    for seed in range(60):
        agrees(seed)


def test_a_contact_on_the_way_back_never_lowers_a_sum() -> None:
    for seed in range(60):
        enough(wired(seed, switched=True))


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_panels_agree_with_a_trial_of_each_position(shard: int) -> None:
    for seed in range(shard, MANY, SHARDS):
        agrees(seed)
        enough(wired(seed, switched=True))


@pytest.mark.parametrize("limit", [0, 1])
def test_a_limit_never_lowers_a_sum(monkeypatch: pytest.MonkeyPatch, limit: int) -> None:
    monkeypatch.setattr(together, "POSITIONS", limit)
    over = sum(enough(wired(seed)) for seed in range(40))
    assert over


def behind(number: int, side: str = "NO", start: str = "TC[1]") -> tuple[Contact, str]:
    """Return a contact of relay K*number* from *start* to a point of its own, and that point."""
    end = f"TC[{2 * number + (side == 'NC')}]"
    return Contact(f"K{number}", side, (start, end)), end


def masters(relays: int) -> Wired:
    """Return the panel of issue #762: a stopped lamp, and *relays* relays behind one master relay."""
    (on, run), (off, stopped) = behind(1), behind(1, "NC")
    each = [behind(n, side, run) for n in range(2, relays + 2) for side in ("NO", "NC")]
    ends = (stopped, *(end for _, end in each))
    return Wired("DC", (on, off, *(x for x, _ in each)), tuple((x, "M", 1) for x in ends))


def chain(relays: int) -> Wired:
    """Return *relays* relays, each behind the NO contact of the one before it, with a load on each side."""
    at, contacts, loads = "TC[1]", list[Contact](), list[tuple[str, str, float]]()
    for n in range(1, relays + 1):
        (off, stopped), (on, run) = behind(n, "NC", at), behind(n, "NO", at)
        contacts += [on, off]
        loads += [(stopped, "M", 1), (run, "M", 1)]
        at = run
    return Wired("DC", tuple(contacts), tuple(loads))


def ring(relays: int) -> Wired:
    """Return a load for each two relays in a ring, on while the first is on and the second is off."""
    contacts, loads = list[Contact](), list[tuple[str, str, float]]()
    for n in range(1, relays + 1):
        on, at = behind(n)
        off = Contact(f"K{n % relays + 1}", "NC", (at, f"TC[{2 * n + 1}]"))
        contacts += [on, off]
        loads.append((off.ends[1], "M", 1))
    return Wired("DC", tuple(contacts), tuple(loads))


@pytest.mark.parametrize("relays", [6, 30])
@pytest.mark.parametrize(("panel", "share"), [(masters, 1), (chain, 1), (ring, 0.5)])
def test_a_large_panel_counts_what_one_position_turns_on(
    panel: Callable[[int], Wired], share: float, relays: int
) -> None:
    drawn = panel(relays)
    if relays == 6:
        assert drawn.most() == relays * share
    built = build(drawn.text(10))
    assert sums(built) == [relays * share] * 2
    # A sum that is only an upper limit is no error.
    found = [level for level, message in about(built) if message.startswith("PS1 supplies")]
    assert found == ["error"] * (relays * share > 10)


def tangled() -> Wired:
    """Return 60 loads, each behind contacts of three of thirty relays. The groups never get small."""
    pick, contacts, loads = random.Random(1), list[Contact](), list[tuple[str, str, float]]()
    points = (f"TC[{n}]" for n in itertools.count(2))
    for _ in range(60):
        at = "TC[1]"
        for number in pick.sample(range(1, 31), 3):
            contacts.append(Contact(f"K{number}", pick.choice(["NO", "NC"]), (at, next(points))))
            at = contacts[-1].ends[1]
        loads.append((at, "M", 1))
    return Wired("DC", tuple(contacts), tuple(loads))


AMPS = "from ferrule.quantities import Amps"


def on_card(text: str, rated: float) -> str:
    """Return *text* with an output rated *rated* in place of the fuse F1, and its common too."""
    card = f"""class Card(Device):
    a = Through("V", "A")
    outs = Group("a", common="V", per_point=Amps({rated}), per_common=Amps({rated}))
with Location("Main"):"""
    lines = [x for x in text.splitlines() if "F1 = Fuse" not in x]
    text = "\n".join(lines).replace("wire(F1)", "wire(CD1.a)")
    text = text.replace('with Location("Main"):', f'{card}\n    CD1 = Card("CD1")')
    return f"from ferrule.device import Device\nfrom ferrule.parts import *\n{AMPS}\n{text}"


def ratings(built: BuiltProject) -> dict[str, tuple[str, str]]:
    """Return the level and the message of each finding about a supply, an output or a common."""
    codes = ("supply-current", "point-current", "common-current")
    return {x.code: (x.level, x.message) for x in built.findings if x.code in codes}


def together_on(panel: Wired, message: str) -> int:
    """Return how many loads *message* names, and ask that one position turns them all on."""
    named = [int(x) for x in re.findall(r"\bH(\d+)", message)]
    behind = {x.ends[1]: x for x in panel.contacts}
    sides = set()
    for at in (panel.loads[n - 1][0] for n in named):
        while at != "TC[1]":
            sides.add((behind[at].tag, behind[at].side))
            at = behind[at].ends[0]
    assert len({tag for tag, _ in sides}) == len(sides)
    return len(named)


def test_past_the_limit_an_error_names_loads_that_are_surely_on_together() -> None:
    panel = tangled()
    found = ratings(build(on_card(panel.text(10), 10)))
    assert {level for level, _ in found.values()} == {"error"} and len(found) == 3
    count = together_on(panel, found["supply-current"][1])
    assert count == together_on(panel, found["point-current"][1]) > 10
    assert f"PS1 supplies {count} A to H" in found["supply-current"][1]
    assert f"CD1.a carries {count} A for H" in found["point-current"][1]
    assert f"CD1's outs carry {count} A together, over " in found["common-current"][1]


def test_past_the_limit_a_sum_that_may_be_too_high_is_a_warning_that_says_so() -> None:
    built = build(on_card(tangled().text(40), 40))
    total, found = built.supplies[0].total, ratings(built)
    assert 40 < total <= 60
    assert {level for level, _ in found.values()} == {"warning"} and len(found) == 3
    assert f"PS1 may supply {total:g} A to H" in found["supply-current"][1]
    assert f"CD1.a may carry {total:g} A for H" in found["point-current"][1]
    assert f"CD1's outs may carry {total:g} A for H" in found["common-current"][1]


def test_a_sum_that_may_be_too_high_hides_no_smaller_one_that_is_sure() -> None:
    # The output switches the neutral. H61 returns 35 A through it. The sum of the other loads, which
    # it feeds, is an upper limit of more than 35 A, and less than 30 A are sure.
    panel = tangled()
    loads = (*((at, "L2", amps) for at, _, amps in panel.loads), ("P", "TC[1]", 35))
    text = on_card(Wired("AC", panel.contacts, loads).text(1000), 30)
    text = text.replace("with power(P):\n", "with power(N):\n")
    for level, message in ratings(build(text)).values():
        assert level == "error" and " 35 A for H61, over " in message


@pytest.mark.parametrize(("fan", "horn"), [(12, 0.02), (0.02, 12)])
def test_a_load_behind_many_parallel_contacts_hides_no_overload(fan: float, horn: float) -> None:
    # Seven stages of two contacts give 128 ways to the horn.
    contacts = [
        Contact(f"{'KA'[i]}{n}", "NO", (f"TC[{n}]", f"TC[{n + 1}]"))
        for n in range(1, 8)
        for i in (0, 1)
    ]
    panel = Wired("DC", tuple(contacts), (("TC[1]", "M", fan), ("TC[8]", "M", horn)))
    found = ratings(build(on_card(panel.text(10), 10)))
    assert [level for level, _ in found.values()] == ["error"] * 3
    text = "PS1 supplies 12.02 A to H1 and H2, over its rating of 10 A"
    assert found["supply-current"][1] == text


@pytest.mark.parametrize(("ma", "watts"), [(333.3333, 8), (333.33334, 8), (416.66667, 10)])
@pytest.mark.parametrize("names", [("A1", "B1"), ("B1", "A1")])
def test_two_sums_that_differ_by_less_than_a_microampere_are_one(
    ma: float, watts: float, names: tuple[str, str]
) -> None:
    horn, valve = names
    text = f"""from ferrule import *
from ferrule.hardware.generic import *
{HEAD["DC"].replace("RATED", "1")}with Location("Main"):
    K1 = ControlRelay("K1", contacts="SPDT").spare("coil")
    {horn} = Horn("{horn}", ma={ma})
    {valve} = SolenoidValve("{valve}", watts={watts})
with Sheet("S"):
    with power(P, ret=M):
        with wire(K1.contact.no): load({horn})
        with wire(K1.contact.nc): load({valve})
"""
    (supply,) = build(text).supplies
    assert supply.total == pytest.approx(ma / 1000, abs=1e-6)


def judged(seed: int) -> None:
    """Ask for errors when one position is over the ratings, and for none when no position is."""
    panel = wired(seed)
    # An output also counts a load that no position turns on. It never adds a load on TC[1] to the
    # loads past the contacts, because no row says which way those feed. Both kinds are left out.
    loads = (x for x in panel.loads if x[0] != "TC[1]")
    loads = tuple(x for x in loads if replace(panel, loads=(x,)).most())
    panel = replace(panel, loads=loads)
    if panel.supply == "DC" and (most := panel.most()):
        for rated, level in ((most * 0.99, "error"), (most, "warning")):
            text = on_card(panel.text(rated), rated)
            found = [each for each, _ in ratings(build(text)).values()]
            assert found == [level] * 3, f"seed {seed}\n{text}"


def test_an_overload_in_one_position_is_an_error() -> None:
    for seed in range(60):
        judged(seed)


@HYPOTHESIS
@pytest.mark.parametrize("shard", range(SHARDS))
def test_many_overloads_in_one_position_are_errors(shard: int) -> None:
    for seed in range(shard, MANY // 2, SHARDS):
        judged(seed)


@pytest.mark.parametrize("limit", [0, 1])
def test_an_overload_past_the_limit_is_an_error_too(
    monkeypatch: pytest.MonkeyPatch, limit: int
) -> None:
    monkeypatch.setattr(together, "POSITIONS", limit)
    for seed in range(60):
        judged(seed)
