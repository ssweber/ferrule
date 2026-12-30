"""Copy the pages of the docs site that stand in `docs/` to `docs_build/`, and write its `llms.txt`.

The nav of `mkdocs.yml` lists every page of the site. A page of the nav that stands in `docs/` is
copied, with the pictures that it shows. Nothing else of `docs/` gets on the site, so a file for
people who work on ferrule stays off it until somebody adds it to the nav. Every page in
`docs/getting-started/` is for users, so one that the nav lacks stops the build. A script writes
each other page of the nav, and `check_docs_site.py` reports a page that no script wrote.

The pages in `docs/` work on GitHub too. There, a link can lead to any file of the repo. In the
copy, a link to a file that is not on the site leads to that file on GitHub.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import shutil
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "mkdocs.yml"
GITHUB = "https://github.com/ssweber/ferrule"
PICTURES = {".svg", ".png"}
# The target of a Markdown link or picture, without its anchor: `](images/pump.svg)`.
LINK = re.compile(r"(?<=\]\()([^()\s#]+)(#[^()\s]*)?(?=\))")
FENCE = re.compile(r"^```.*?^```$", re.M | re.S)


@dataclass(frozen=True)
class Page:
    """A page of the site. `section` is None for a page that stands alone at the top of the nav."""

    section: str | None
    title: str
    path: str

    @property
    def address(self) -> str:
        """The address of the page on the site: `devices/`, or nothing for the home page."""
        path = self.path.removesuffix(".md")
        if path.split("/")[-1] == "index":
            path = path.removesuffix("index").removesuffix("/")
        return f"{path}/" if path else ""


def site_config(file: Path = CONFIG) -> dict[str, Any]:
    """Return the settings in *file*, the `mkdocs.yml` of the site."""
    # Only the dependency group `docs` has yaml. The tests import this module without it.
    import yaml

    class Loader(yaml.SafeLoader):
        """Reads `!!python/name:`, which names a function for zensical, as plain text."""

    Loader.add_multi_constructor("tag:yaml.org,2002:python/name:", lambda _, name, node: name)
    return yaml.load(file.read_text(encoding="utf-8"), Loader)  # noqa: S506


def pages_of(nav: list[Any], section: str | None = None) -> Iterator[Page]:
    """Yield each page that *nav* lists, in order. A link to another site is no page."""
    for entry in nav:
        if not isinstance(entry, dict):
            raise SystemExit(f"mkdocs.yml: give the page {entry} a title in the nav.")
        for title, target in entry.items():
            if isinstance(target, list):
                yield from pages_of(target, section or title)
            elif "://" not in target:
                yield Page(section, title, target)


def prepare_page(
    text: str, path: str, pages: set[str], root: Path, ref: str
) -> tuple[str, set[str]]:
    """Return *text*, the page docs/*path*, with its links for the site, and the pictures it shows.

    *pages* are the paths of the pages on the site. A link to any other file of the repo becomes
    its address on GitHub at *ref*.
    """
    pictures: set[str] = set()

    def link(found: re.Match[str]) -> str:
        target, anchor = found[1], found[2] or ""
        if ":" in target:
            return found[0]
        file = posixpath.normpath(posixpath.join("docs", posixpath.dirname(path), target))
        in_docs = file.removeprefix("docs/")
        if file != in_docs and in_docs in pages:
            return found[0]
        if not (root / file).exists():
            raise SystemExit(f"docs/{path} links to {target}, and the repo has no such file.")
        if file != in_docs and Path(file).suffix in PICTURES:
            pictures.add(in_docs)
            return found[0]
        kind = "tree" if (root / file).is_dir() else "blob"
        return f"{GITHUB}/{kind}/{ref}/{file}{anchor}"

    # Text in a code block that looks like a link is code, such as `TB1[f](x)`.
    parts, at = [], 0
    for fence in FENCE.finditer(text):
        parts += [LINK.sub(link, text[at : fence.start()]), fence[0]]
        at = fence.end()
    return "".join([*parts, LINK.sub(link, text[at:])]), pictures


def prepare(root: Path, pages: list[Page], output: Path, ref: str) -> list[str]:
    """Empty *output* and copy to it the pages in *root*/docs. Return the paths of those pages.

    The stylesheets of the site and the pictures of the pages are copied too.
    """
    docs = root / "docs"
    guide = {path.relative_to(docs).as_posix() for path in docs.glob("getting-started/*.md")}
    if missing := sorted(guide - {page.path for page in pages}):
        raise SystemExit(f"Add to the nav of mkdocs.yml: {', '.join(missing)}")
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(docs / "stylesheets", output / "stylesheets")
    paths = {page.path for page in pages}
    authored = [page.path for page in pages if (docs / page.path).is_file()]
    for path in authored:
        text, pictures = prepare_page(
            (docs / path).read_text(encoding="utf-8"), path, paths, root, ref
        )
        (output / path).parent.mkdir(parents=True, exist_ok=True)
        (output / path).write_text(text, encoding="utf-8", newline="\n")
        for picture in pictures:
            (output / picture).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(docs / picture, output / picture)
    return authored


def llms_text(config: Mapping[str, Any], pages: list[Page]) -> str:
    """Return the text of `llms.txt`, which lists each page of the site for an AI agent."""
    lines = [f"# {config['site_name']}", "", f"> {config['site_description']}"]
    section: str | None = ""
    for page in pages:
        if page.section is None or page.section != section:
            lines += ["", f"## {page.section or page.title}", ""]
        section = page.section
        lines.append(f"- [{page.title}]({config['site_url']}{page.address})")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the pages of the docs site.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs_build")
    parser.add_argument(
        "--ref", default="main", help="the tag or branch of the links to files on GitHub"
    )
    args = parser.parse_args()
    config = site_config()
    pages = list(pages_of(config["nav"]))
    authored = prepare(ROOT, pages, args.output_dir, args.ref)
    (args.output_dir / "llms.txt").write_text(
        llms_text(config, pages), encoding="utf-8", newline="\n"
    )
    print(f"Copied {len(authored)} of the {len(pages)} pages. A script writes each other page.")


if __name__ == "__main__":
    main()
