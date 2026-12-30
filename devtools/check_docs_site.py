"""Check the built docs site: its pages are those of the nav, and each link in them leads somewhere.

`zensical build --strict` does not see a page that is missing from the nav, or a link to an anchor
that is not there. This check reads the HTML that it wrote. The nav of `mkdocs.yml` also decides
what is public, so a page that the nav doesn't list is an error.
"""

from __future__ import annotations

import argparse
import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from prepare_docs import CONFIG, ROOT, Page, pages_of, site_config

# What a script may put in docs_build/. Every other file, such as a PDF, got there by mistake.
KINDS = {".md", ".svg", ".png", ".css", ".js"}


class Links(HTMLParser):
    """Collects the anchors of a page of HTML, and the address of each link and picture in it."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.anchors: set[str] = set()
        self.targets: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "id" and value:
                self.anchors.add(value)
            elif name in ("href", "src") and value:
                self.targets.append(value)


def file_of(address: str) -> str:
    """Return the file of the site that *address*, a path on the site, opens."""
    if not address or address.endswith("/"):
        return f"{address}index.html"
    return address if posixpath.splitext(address)[1] else f"{address}/index.html"


def broken_links(site: Path, site_url: str) -> list[str]:
    """Return a line for each link in a page or in `llms.txt` that leads nowhere on the site.

    A link to another site is not checked. An address under *site_url* counts as a link of the
    site.
    """
    home = urlsplit(site_url)
    pages = {
        path.relative_to(site).as_posix(): Links(path.read_text(encoding="utf-8"))
        for path in sorted(site.rglob("*.html"))
    }
    found = []

    def check(file: str, target: str) -> None:
        url = urlsplit(target)
        if url.scheme or url.netloc:
            # The slash makes "https://pyrung.com/ferrule" an address of the site too.
            if url.netloc != home.netloc or not f"{url.path}/".startswith(home.path):
                return
            path = url.path.removeprefix(home.path.rstrip("/")).lstrip("/")
        elif url.path.startswith("/"):
            if not url.path.startswith(home.path):
                found.append(f"{file}: {target} leads out of the site")
                return
            path = url.path.removeprefix(home.path)
        elif url.path:
            path = posixpath.normpath(posixpath.join(posixpath.dirname(file), url.path))
            path = "" if path == "." else path + "/" * url.path.endswith("/")
        else:
            path = file
        opened = file_of(unquote(path))
        if not (site / opened).is_file():
            found.append(f"{file}: {target} leads to no page or file")
        elif url.fragment and opened in pages and file != "404.html":
            # The theme gives the error page a link to a heading that this page doesn't have.
            if unquote(url.fragment) not in pages[opened].anchors:
                found.append(f"{file}: {target} leads to an anchor that is not on the page")

    for file, links in pages.items():
        for target in dict.fromkeys(links.targets):
            check(file, target)
    llms = (site / "llms.txt").read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", llms):
        check("llms.txt", target)
    return found


def wrong_pages(docs: Path, site: Path, pages: list[Page]) -> list[str]:
    """Return a line for each page of the nav that is missing, and for each file too many."""
    listed = {page.path for page in pages}
    prepared = {path.relative_to(docs).as_posix() for path in docs.rglob("*.md")}
    found = [f"{path} is in the nav, and no script wrote it" for path in sorted(listed - prepared)]
    found += [
        f"{path} is in {docs.name}, and the nav does not list it"
        for path in sorted(prepared - listed)
    ]
    found += [
        f"{path.relative_to(docs).as_posix()} is in {docs.name}, and it is no part of a site"
        for path in sorted(docs.rglob("*"))
        if path.is_file() and path.suffix not in KINDS and path != docs / "llms.txt"
    ]
    routes = {file_of(page.address) for page in pages}
    built = {path.relative_to(site).as_posix() for path in site.rglob("*.html")} - {"404.html"}
    found += [f"the site has no {path}" for path in sorted(routes - built)]
    found += [
        f"the site has {path}, which no page of the nav makes" for path in sorted(built - routes)
    ]
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the built docs site.")
    parser.add_argument("--docs-dir", type=Path, default=ROOT / "docs_build")
    parser.add_argument("--site-dir", type=Path, default=ROOT / "site")
    args = parser.parse_args()
    config = site_config(CONFIG)
    pages = list(pages_of(config["nav"]))
    found = wrong_pages(args.docs_dir, args.site_dir, pages)
    found += broken_links(args.site_dir, config["site_url"])
    if found:
        raise SystemExit("\n".join(["The docs site has mistakes:", *(f"  {one}" for one in found)]))
    print(f"The {len(pages)} pages of the site are there, and their links work.")


if __name__ == "__main__":
    main()
