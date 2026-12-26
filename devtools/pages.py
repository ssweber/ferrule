"""Show how each page of the pinned drawings differs from a git commit.

    uv run python devtools/pages.py [--ref REF] [--all] [--out DIR]

The pinned drawings are the ones of `tests/test_unbroken.py`: Tumbler, the
pump and the drawings of `tests/test_shapes.py`, each in the styles of
`tests/ways.py`. The script draws every page of them twice: with the code,
the tests and the examples of the commit, and with those of your working
tree. It never reads the hashes of `tests/unbroken_pages.json`, because a
commit in the middle of a change can hold old ones.

The script writes `compare.html`. The page shows each page that differs:
both versions on top of each other, and then each version alone. A shape
that only the commit has is red, a shape that only this tree has is green,
and a shape that both have is gray. Black is where a red shape and a green
one cover each other. Each picture shows the part of the page that changed.
Click it to see the whole page. Tumbler and the pump come first, then the
shapes that somebody wrote by hand, then the generated ones. `compare.html`
has the first 40 pages and says how many more differ. `--all` shows them
all. A drawing that either version can't draw is listed with its error.

The output goes to `dist/pages`, which git ignores. It holds pages of
Tumbler, so never commit it.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Collection, Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from compared import ROOT, changed, overlay, size, unpack

OUT = ROOT / "dist" / "pages"
LIMIT = 40
# The processes that draw one version. Both versions are drawn at the same time.
WORKERS = max(1, min(3, (os.cpu_count() or 1) // 2))
# How far the picture of a change reaches past the shapes that changed, and the smallest share of
# the page that it shows.
MARGIN = 36
CLOSEST = 0.3
# The first commit with `tests/ways.py`, which has the styles that this script draws in.
OLDEST = "c5cb0cb (2026-12-18)"

Key = tuple[str, str]
"""A drawing in one style: the name of the style in `tests/ways.py`, and the name of the drawing."""

STYLE = """
body{font-family:sans-serif;margin:1em 2em}
img{border:1px solid #ccc;box-sizing:border-box;width:100%}
.alone{display:flex;gap:1%}
figure{margin:0 0 .5em;flex:0 1 49.5%}
"""


@dataclass(frozen=True)
class Drawing:
    """The pages of one drawing in one style, as one version draws them.

    `pages` has the name of each page's SVG file, by the number that the
    page prints. The name is a hash of the SVG, so pages with equal names
    are equal. `error` is the last line of the error that stopped the
    drawing, or "".
    """

    way: str
    name: str
    pages: dict[str, str]
    error: str = ""

    @property
    def key(self) -> Key:
        return self.way, self.name


@dataclass(frozen=True)
class Pair:
    """One page that differs: its SVG file in each version, or None where the version has no such page."""

    heading: str
    label: str
    old: str | None
    new: str | None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--ref", default="main", help="the git commit (default main)")
    parser.add_argument("--all", action="store_true", help=f"show more than {LIMIT} pages")
    parser.add_argument(
        "--out", type=Path, default=OUT, help=f"the folder to write (default {OUT})"
    )
    # Used by the script itself, to draw with the code of one tree into a folder.
    parser.add_argument("--draw", nargs=2, type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.draw is not None:
        tree, svgs = args.draw
        json.dump([asdict(d) for d in _drawn(tree, svgs, json.load(sys.stdin))], sys.stdout)
        return 0
    with tempfile.TemporaryDirectory() as folder:
        before = Path(folder).resolve()
        if not unpack(args.ref, ("src/ferrule", "tests", "examples"), before):
            return 1
        if too_old(before):
            print(
                f"{args.ref} is too old. The oldest commit that works is {OLDEST}.", file=sys.stderr
            )
            return 1
        try:
            print(compare(before, ROOT, args.ref, args.out, None if args.all else LIMIT))
        except subprocess.CalledProcessError as failed:
            print(failed.stderr, file=sys.stderr)
            where = "the working tree" if str(ROOT) in failed.cmd else args.ref
            print(f"The code of {where} could not draw the pages.", file=sys.stderr)
            return 1
    print(f"Wrote {args.out / 'compare.html'}")
    return 0


def too_old(tree: Path) -> bool:
    """Say whether *tree* is from a commit before `OLDEST`."""
    return not (tree / "tests" / "ways.py").exists()


# ── Drawing with the code of one tree ──────────────────────────────────


def draw(tree: Path, svgs: Path, keys: Collection[Key] | None = None) -> list[Drawing]:
    """Draw the pinned drawings with the code, the tests and the examples of *tree*.

    The function writes the SVG of each page to the folder *svgs*, and
    returns the drawings in the order in which `compare.html` shows them.
    With *keys*, it draws only those, and leaves out one that *tree* does
    not have.
    """
    # The folder of the script stays on the path, so that the script finds compared.py. The
    # option -I would take it off.
    drawn = subprocess.run(
        [sys.executable, "-E", "-s", __file__, "--draw", str(tree), str(svgs)],
        input=json.dumps(None if keys is None else list(keys)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [Drawing(**drawing) for drawing in json.loads(drawn.stdout)]


def _drawn(tree: Path, svgs: Path, keys: list[Key] | None) -> list[Drawing]:
    """Return what `draw` returns, in a process that has imported no ferrule yet."""
    _use(tree)
    import test_unbroken as pinned

    if keys is None:
        made = pinned.shapes.generated()
        keys = [(way, name) for way in pinned.WAYS for name in pinned.names(way)]
        keys.sort(key=lambda key: (key[1] not in pinned.EXAMPLES, key[1] in made))
    ways: dict[str, list[str]] = {}
    for way, name in keys:
        if way in pinned.WAYS and name in pinned.texts_by_id:
            ways.setdefault(name, []).append(way)
    wanted = [(name, styles, svgs) for name, styles in ways.items()]
    if len(wanted) < 20:
        # Each worker imports the tests first, which takes longer than a few drawings.
        found = [_draw_one(one) for one in wanted]
    else:
        with ProcessPoolExecutor(WORKERS, initializer=_use, initargs=(tree,)) as pool:
            found = list(pool.map(_draw_one, wanted, chunksize=4))
    drawn = {drawing.key: drawing for drawings in found for drawing in drawings}
    return [drawn[way, name] for way, name in keys if (way, name) in drawn]


def _use(tree: Path) -> None:
    """Make this process import ferrule and the tests from *tree*."""
    sys.path[:0] = [str(tree / "src"), str(tree / "tests")]
    import ferrule

    # The installed ferrule must not stand in for the code of the commit.
    if not Path(ferrule.__file__).resolve().is_relative_to(tree.resolve()):
        raise ImportError(f"Python imported {ferrule.__file__} in place of the code in {tree}")


def _draw_one(wanted: tuple[str, list[str], Path]) -> list[Drawing]:
    """Draw one drawing in each of its styles, as `hashes()` of `tests/test_unbroken.py` does."""
    import test_unbroken as pinned

    import ferrule
    from ferrule.grid.page import draw as draw_page
    from ferrule.grid.page import package
    from ferrule.svg import svg

    name, ways, svgs = wanted
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "panel.py"
            path.write_text(pinned.texts_by_id[name], encoding="utf-8")
            built = ferrule.build(ferrule.record(path))
    except Exception as error:
        return [Drawing(way, name, {}, _last_line(error)) for way in ways]
    found: list[Drawing] = []
    for way in ways:
        pages: dict[str, str] = {}
        try:
            for page in package(built, pinned.WAYS[way]).pages:
                # The pages of the oldest commits have no note.
                plain = replace(page, note="") if hasattr(page, "note") else page
                text = svg(draw_page(built, plain)).encode()
                pages[page.label] = f"{hashlib.sha256(text).hexdigest()}.svg"
                (svgs / pages[page.label]).write_bytes(text)
        except Exception as error:
            found.append(Drawing(way, name, {}, _last_line(error)))
        else:
            found.append(Drawing(way, name, pages))
    return found


def _last_line(error: Exception) -> str:
    """Return the last line that Python prints for *error*."""
    return "".join(traceback.format_exception_only(error)).strip().splitlines()[-1]


# ── Comparing ──────────────────────────────────────────────────────────


def compare(
    before: Path,
    after: Path,
    ref: str,
    out: Path,
    limit: int | None = LIMIT,
    keys: Collection[Key] | None = None,
) -> str:
    """Write `compare.html` to *out*, and return how many pages differ, in words.

    *before* and *after* are folders with the `src`, `tests` and `examples`
    of the two versions. *ref* is what the page calls *before*. The page
    shows *limit* pages, or every page when *limit* is None. With *keys*,
    only those drawings are compared.
    """
    with tempfile.TemporaryDirectory() as folder:
        svgs = Path(folder)
        with ThreadPoolExecutor(2) as both:
            drawn = both.map(lambda tree: draw(tree, svgs, keys), (before, after))
            olds, news = ({d.key: d for d in drawings} for drawings in drawn)
        same = 0
        pairs: list[Pair] = []
        failed: list[str] = []
        for key in dict.fromkeys([*news, *olds]):
            old, new = olds.get(key), news.get(key)
            errors = [
                f"{key[1]}, {key[0]}, could not be drawn {where}: {drawing.error}"
                for where, drawing in ((f"at {ref}", old), ("in the working tree", new))
                if drawing and drawing.error
            ]
            failed += errors
            if errors:
                # One version has no pages, so every page of the other would look added or gone.
                continue
            differ = list(_pairs(key, old, new, ref))
            labels = {*(old.pages if old else ()), *(new.pages if new else ())}
            same += len(labels) - len(differ)
            pairs += differ
        shown = pairs[:limit]
        said = f"Pages that differ from {ref}: {len(pairs)}. Pages that are the same: {same}."
        if failed:
            said += f" Errors while drawing: {len(failed)}."
        if len(shown) < len(pairs):
            said += (
                f" Pages that differ and are left out: {len(pairs) - len(shown)}."
                f' To see them all, run: make pages PAGES_ARGS="--ref {ref} --all"'
            )
        _write(shown, failed, said, ref, out, svgs)
    return said


def _pairs(key: Key, old: Drawing | None, new: Drawing | None, ref: str) -> Iterator[Pair]:
    """Yield each page of a drawing that differs, matched by the number that the page prints."""
    befores = old.pages if old else {}
    afters = new.pages if new else {}
    heading = f"{key[1]}, {key[0]}"
    if old is None:
        heading += f" (not at {ref})"
    elif new is None:
        heading += f" (only at {ref})"
    elif len(befores) != len(afters):
        heading += f" ({len(befores)} pages at {ref}, {len(afters)} in this tree)"
    for label in dict.fromkeys([*afters, *befores]):
        if befores.get(label) != afters.get(label):
            yield Pair(heading, label, befores.get(label), afters.get(label))


def _write(
    pairs: list[Pair], failed: list[str], said: str, ref: str, out: Path, svgs: Path
) -> None:
    """Write `compare.html`, and in `svg/` the SVG files that it shows.

    *svgs* is the folder with the files of *pairs*. *failed* has a line for
    each drawing that a version could not draw.
    """
    shutil.rmtree(out / "svg", ignore_errors=True)
    (out / "svg").mkdir(parents=True)
    title = html.escape(f"Pinned pages against {ref}")
    parts = [
        f"<!doctype html><meta charset='utf-8'><title>{title}</title><style>{STYLE}</style>",
        f"<h1>{title}</h1><p>{html.escape(said)}</p>",
        f"<p>Red is only at {html.escape(ref)}, green is only in this tree, and gray is in both. "
        "Black is where red and green cover each other. Each picture shows the part of the page "
        "that changed. Click it to see the whole page.</p>",
    ]
    if failed:
        lines = "".join(f"<li>{html.escape(line)}</li>" for line in failed)
        parts.append(f"<h2>Could not be drawn</h2><ul>{lines}</ul>")
    heading = ""
    for n, pair in enumerate(pairs, 1):
        if pair.heading != heading:
            heading = pair.heading
            parts.append(f"<h2>{html.escape(heading)}</h2>")
        parts.append(f"<h3>Page {html.escape(pair.label)}</h3>")
        old, new = (
            None if file is None else (svgs / file).read_text(encoding="utf-8")
            for file in (pair.old, pair.new)
        )
        part = ""
        if old is not None and new is not None:
            if size(old) != size(new):
                parts.append("<p>The size of the paper differs.</p>")
            elif points := changed(old, new):
                part = _part(points, *size(new))
            else:
                parts.append("<p>Both look the same. Only the names in the SVG files differ.</p>")
            parts.append(_figure(out, f"{n}-both", overlay(old, new), "", part))
        alone = ""
        if old is not None:
            alone += _figure(out, f"{n}-old", old, ref, part)
        if new is not None:
            alone += _figure(out, f"{n}-new", new, "This tree", part)
        parts.append(f"<div class='alone'>{alone}</div>")
    (out / "compare.html").write_text("\n".join(parts) + "\n", encoding="utf-8")


def _part(points: list[tuple[float, float]], width: float, height: float) -> str:
    """Return the end of an address that shows only the part of the page around *points*.

    *width* and *height* are the size of the page. The part has the same
    proportions, because the browser gives the picture the size of the
    whole page.
    """
    xs, ys = zip(*points, strict=True)
    left, top = min(xs) - MARGIN, min(ys) - MARGIN
    wide, high = max(xs) + MARGIN - left, max(ys) + MARGIN - top
    share = min(1, max(wide / width, high / height, CLOSEST))
    x = min(max(0, left - (share * width - wide) / 2), (1 - share) * width)
    y = min(max(0, top - (share * height - high) / 2), (1 - share) * height)
    box = ",".join(f"{v:.1f}" for v in (x, y, share * width, share * height))
    return f"#svgView(viewBox({box}))"


def _figure(out: Path, name: str, svg: str, caption: str, part: str) -> str:
    """Write *svg* to `svg/`, and return the HTML of its picture, which links to the whole page."""
    file = f"svg/{name}.svg"
    (out / file).write_text(svg, encoding="utf-8")
    return (
        f"<figure><figcaption>{html.escape(caption)}</figcaption>"
        f"<a href='{file}'><img loading='lazy' src='{file}{part}'></a></figure>"
    )


if __name__ == "__main__":
    sys.exit(main())
