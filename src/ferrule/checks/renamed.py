"""Find each tag of the lock that has another tag in the drawing now.

A new tag fits an old one when it has the same wire numbers at the same pins. A device that
changed its tag and its wires at the same time fits nothing, and its wires count as new.
"""

from pathlib import Path

from ferrule.findings import Finding, count, finding, site
from ferrule.lock import and_list, ends_of, toml_text
from ferrule.model import Model


def renamed(model: Model) -> dict[str, list[str]]:
    """Return each tag that is only in the lock, with the tags of the drawing that fit it.

    A wire between two tags that both changed has a new number. So a number that the lock and the
    drawing don't share fits any other one. Then one number that is not a rail has to be the same,
    because many devices are on a rail. The terminals of a strip can change, so a strip fits by
    its numbers alone.
    """
    nodes = [(node.text.split(":", 1)[0], node.kind) for node in model.collected.nodes]
    runs = {tag for tag, kind in nodes if kind == "terminal"}
    was, now = _numbers(model.lock_read), _numbers(model.lock_wires)
    shared = {*model.lock_read.values()} & {*model.lock_wires.values()}
    telling = shared - {str(point.name) for point in model.points if point.origin == "rail"}

    def marks(wires: list[tuple[str, str]], run: bool) -> list[tuple[str, str]]:
        """Return each pin and its number. A strip or a cable, for which *run* is True, has no pins."""
        return sorted(("" if run else p, n if n in shared else "") for p, n in wires)

    found: dict[str, list[str]] = {}
    for old in was.keys() - {tag for tag, _ in nodes}:
        numbers = {number for _, number in was[old]}
        if numbers <= shared or numbers & telling:
            new = [(tag, tag in runs) for tag in sorted(now.keys() - was.keys())]
            if fits := [tag for tag, run in new if marks(now[tag], run) == marks(was[old], run)]:
                found[old] = fits
    return {old: found[old] for old in was if old in found}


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


def _numbers(lines: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    """Return the pin and the number of each wire end, by tag."""
    found: dict[str, list[tuple[str, str]]] = {}
    for line, number in lines.items():
        for end in ends_of(line):
            tag, colon, pin = end.partition(":")
            if colon:
                found.setdefault(tag, []).append((pin, number))
    return found
