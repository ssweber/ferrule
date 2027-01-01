"""Find each tag of the lock that got another tag in the drawing, by the numbers of its wires.

Two tags fit when they have all their numbers in common. When some differ, a number counts only if
it joins the tag to one other device, because many devices are on one rail or behind one fuse. When
every tag of a row changed, none fits, because a new row in place of the old one looks the same.
"""

from collections import Counter
from pathlib import Path

from ferrule.findings import Finding, count, finding, site
from ferrule.lock import and_list, ends_of, toml_text
from ferrule.model import Model


def renamed(model: Model) -> dict[str, list[str]]:
    """Return each tag that is only in the lock, with the tags of the drawing that it can be now."""
    was, now = _numbers(model.lock_read), _numbers(model.lock_wires)
    locked, drawn = {*model.lock_read.values()}, {*model.lock_wires.values()}
    pins = {(*n.text.split(":", 1),) for n in model.collected.nodes if ":" in n.text}
    # Wires run on through a strip or a cable, whose terminals can change. A rail counts as 3.
    runs = {n.text.split(":")[0] for n in model.collected.nodes if n.kind == "terminal"}
    joins = Counter(n for t, each in was.items() if t not in runs for n in {*each.values()})
    joins.update({str(point.name): 3 for point in model.points if point.origin == "rail"})

    def alike(old: dict[str, str], new: dict[str, str], tag: str) -> int:
        """Return how many numbers the tag of *new* shares with that of *old*, or 0 for no fit."""
        both = {n for p, n in old.items() if tag in runs or new.get(p, n) == n} & {*new.values()}
        gone, added = {*old.values()} - both, {*new.values()} - both
        # A wire whose other end has another tag too got a new number.
        unknown = min(len(gone - drawn), len(added - locked))
        telling = [n for n in both if joins[n] < 3]
        fits = len(telling) > 2 * (min(len(gone), len(added)) - unknown) or not gone | added
        return len(both) if fits and all((tag, pin) in pins for pin in old) else 0

    found: dict[str, list[str]] = {}
    tags = {tag for tag, *_ in pins}
    lost, new = [tag for tag in was if tag not in tags], sorted(now.keys() - was.keys())
    while lost and new:
        score = {(a, b): alike(was[a], now[b], b) for a in lost for b in new}
        most = {a: max(score[a, b] for b in new) for a in lost}
        best = {b: max(score[a, b] for a in lost) for b in new}
        fits = {a: [b for b in new if 0 < score[a, b] == most[a] == best[b]] for a in lost}
        taken = Counter(b for each in fits.values() for b in each)
        sure = {a: each for a, each in fits.items() if [taken[b] for b in each] == [1]}
        found |= sure or {a: each for a, each in fits.items() if each}
        # With the old numbers of these wires, the tags at their other ends can fit too.
        pairs = [(was[a], now[b]) for a, (b,) in sure.items() if b not in runs]
        both = [(o.get(p, n), n) for o, each in pairs for p, n in each.items()]
        same = {n: o for o, n in both if o not in drawn and n not in locked}
        now = {tag: {p: same.get(n, n) for p, n in each.items()} for tag, each in now.items()}
        lost = [a for a in lost if a not in sure] if sure else []
        new = [b for b in new if [b] not in sure.values()]
    return found


def renamed_finding(model: Model, old: str, now: dict[str, list[str]]) -> Finding:
    """Return the warning about the tag *old* of the lock. *now* has the tags that each can be."""
    wires = [w for w in model.lock_read if any(e.startswith(f"{old}:") for e in ends_of(w))]
    at = model.lock.where("wires", wires[0])
    # To replace R2: would also change the end SCR2:A1, which another warning can have put there.
    ends = [end for wire in model.lock_read for end in ends_of(wire)]
    ends += [f"{tag}:" for other in now if other != old for tag in now[other]]
    inside = any(f"{old}:".lower() in end[1:].lower() for end in ends)
    ways = []
    for new in now[old]:
        was, tag = (toml_text(each)[1:-1] for each in (old, new))
        way = f"`{was}:` with `{tag}:`"
        way = f'`"{was}:` with `"{tag}:` and `> {was}:` with `> {tag}:`' if inside else way
        ways.append(f"if {old} is {new} now, replace {way} in {Path(at.file).name}")
    hint = (
        f"{'. Or, '.join(ways)}. Do that before you run `ferrule lock`, and the wires keep their "
    )
    hint += f"numbers and terminals. If {old} is gone, leave the lock as it is"
    project = model.project
    recs = [*project.devices, *(each._rec for each in (*project.strips, *project.cables))]
    sites = [site(rec.where, token=f'"{rec.tag}"') for rec in recs if rec.tag in now[old]]
    sites.append(site(at, token=wires[0]))
    problem = f"The drawing has no {old}, which has {count(len(wires), 'wire')} in the lock. "
    problem += f"The wires of {and_list(now[old])} fit them."
    return finding("lock-renamed", *sites, problem=problem, hint=hint, level="warning")


def _numbers(lines: dict[str, str]) -> dict[str, dict[str, str]]:
    """Return the number at each pin of each tag, without the wires from a tag to itself."""
    found: dict[str, dict[str, str]] = {}
    for line, number in lines.items():
        ends = [end.split(":", 1) for end in ends_of(line) if ":" in end]
        for tag, pin in ends if len(dict(ends)) == len(ends) else ():
            found.setdefault(tag, {})[pin] = number
    return found
