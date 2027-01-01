"""Find each device, strip or cable whose tag in the lock differs from its tag in the drawing.

A new tag fits an old one when it has the same wire numbers at the same pins. A device that
changed its tag and its wires at the same time fits nothing. A device whose neighbors all have
new tags too can fit nothing either, because the numbers between them are new.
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
    tags = {node.text.split(":", 1)[0] for node in model.collected.nodes}
    strips = {strip._rec.tag for strip in model.project.strips}
    was, now = _numbers(model.lock_read), _numbers(model.lock_wires)
    shared = {*model.lock_read.values()} & {*model.lock_wires.values()}
    telling = shared - {str(point.name) for point in model.points if point.origin == "rail"}

    def marks(wires: list[tuple[str, str]], strip: bool) -> list[tuple[str, str]]:
        """Return each pin and its number, without the pins for a strip."""
        return sorted(("" if strip else p, n if n in shared else "") for p, n in wires)

    found: dict[str, list[str]] = {}
    for old in was.keys() - tags:
        numbers = {number for _, number in was[old]}
        if numbers <= shared or numbers & telling:
            new = [(tag, tag in strips) for tag in sorted(now.keys() - was.keys())]
            if fits := [tag for tag, s in new if marks(now[tag], s) == marks(was[old], s)]:
                found[old] = fits
    return {old: found[old] for old in was if old in found}


def renamed_finding(model: Model, old: str, now: dict[str, list[str]]) -> Finding:
    """Return the warning about the tag *old* of the lock. *now* has the tags that each can be."""
    wires = [w for w in model.lock_read if any(e.startswith(f"{old}:") for e in ends_of(w))]
    at = model.lock.where("wires", wires[0])
    # A replacement of `R2:` also changes `SCR2:A1`. That end can be in the lock already, or the
    # hint of another warning can put it there.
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
    have = "has" if len(now[old]) == 1 else "each have"
    problem += f"{and_list(now[old])} {have} the same wire numbers."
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
