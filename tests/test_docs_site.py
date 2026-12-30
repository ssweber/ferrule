"""The docs site gets the pages of its nav, a page for each public name, and links that work.

`make docs-check` builds the real site. These tests run without the packages of the group `docs`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from check_docs_site import broken_links, wrong_pages
from prepare_docs import Page, llms_text, pages_of, prepare

import ferrule
from ferrule.device import Device

ROOT = Path(__file__).parent.parent
SITE = "https://pyrung.com/ferrule/"


@pytest.fixture(scope="module")
def reference() -> ModuleType:
    """The script docs/gen_reference.py as a module."""
    spec = importlib.util.spec_from_file_location("gen_reference", ROOT / "docs/gen_reference.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks for its module there.
    sys.modules["gen_reference"] = module
    spec.loader.exec_module(module)
    return module


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def test_the_nav_gives_each_page_its_section_and_its_address() -> None:
    nav = [
        {"Guide": [{"Home": "index.md"}, {"Start": "start/quick.md"}]},
        {"Devices": [{"Overview": "devices/index.md"}, {"PyPI": "https://pypi.org/"}]},
        {"Looks": "look.md"},
    ]
    pages = list(pages_of(nav))
    assert [(page.section, page.address) for page in pages] == [
        ("Guide", ""),
        ("Guide", "start/quick/"),
        ("Devices", "devices/"),
        (None, "look/"),
    ]
    text = llms_text({"site_name": "x", "site_description": "y", "site_url": SITE}, pages)
    assert text.count("## Guide") == 1
    assert f"## Looks\n\n- [Looks]({SITE}look/)\n" in text


def test_only_the_pages_of_the_nav_and_their_pictures_are_copied(tmp_path: Path) -> None:
    page = """\
[next](start/quick.md#one) [code](../src/a.py#L3) [rules](decisions.md) [web](https://a.b/c)
![drawing](images/used.svg) [folder](../src)

```python
x = names[0](missing.md)
```
"""
    files = {
        "docs/index.md": page,
        "docs/start/quick.md": "[back](../index.md)",
        "docs/decisions.md": "",
        "docs/images/used.svg": "<svg/>",
        "docs/images/other.svg": "<svg/>",
        "docs/stylesheets/extra.css": "",
        "src/a.py": "",
        "out/old.md": "",
    }
    write(tmp_path, files)
    pages = [Page(None, "a", path) for path in ("index.md", "start/quick.md", "made.md")]
    out = tmp_path / "out"
    assert prepare(tmp_path, pages, out, "v1.0") == ["index.md", "start/quick.md"]
    copied = {path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()}
    assert copied == {
        *("index.md", "start/quick.md", "images/used.svg", "stylesheets/extra.css"),
    }
    github = "https://github.com/ssweber/ferrule"
    text = (out / "index.md").read_text(encoding="utf-8")
    assert text == (
        page.replace("../src/a.py", f"{github}/blob/v1.0/src/a.py")
        .replace("](decisions.md", f"]({github}/blob/v1.0/docs/decisions.md")
        .replace("](../src)", f"]({github}/tree/v1.0/src)")
    )


def test_a_link_to_a_missing_file_stops_the_build(tmp_path: Path) -> None:
    write(tmp_path, {"docs/index.md": "[a](gone.md)", "docs/stylesheets/extra.css": ""})
    with pytest.raises(SystemExit, match=r"docs/index.md links to gone.md, and the repo has no"):
        prepare(tmp_path, [Page(None, "a", "index.md")], tmp_path / "out", "main")


def test_a_page_of_the_guide_that_the_nav_lacks_stops_the_build(tmp_path: Path) -> None:
    files = ("index.md", "decisions.md", "getting-started/a.md", "getting-started/new.md")
    write(tmp_path, {f"docs/{name}": "" for name in files})
    pages = [Page(None, "a", "index.md"), Page(None, "b", "getting-started/a.md")]
    with pytest.raises(SystemExit, match=r"nav of mkdocs.yml: getting-started/new.md$"):
        prepare(tmp_path, pages, tmp_path / "out", "main")


def test_the_check_reports_each_link_that_leads_nowhere(tmp_path: Path) -> None:
    links = [
        *("start/", "start/#one", f"{SITE}start/", "/ferrule/start/", "a.css", "#top", "."),
        *("https://pyrung.com/pyrung/", "https://github.com/gone", "mailto:a@b.c"),
    ]
    wrong = ["gone/", "start/#two", f"{SITE}gone/", "/pyrung/", "#bottom", "b.css"]
    html = '<h1 id="top"></h1>' + "".join(f'<a href="{link}"></a>' for link in links + wrong)
    files = {"index.html": html, "start/index.html": '<h1 id="one"></h1>', "a.css": ""}
    write(tmp_path, {**files, "llms.txt": f"[a]({SITE}start/) [b]({SITE}lost/)"})
    found = broken_links(tmp_path, SITE)
    assert [line.split()[1] for line in found] == [*wrong, f"{SITE}lost/"]


def test_the_check_reports_a_page_that_the_nav_or_the_site_lacks(tmp_path: Path) -> None:
    docs, site = tmp_path / "docs_build", tmp_path / "site"
    write(docs, {"index.md": "", "extra.md": "", "package.pdf": "", "llms.txt": ""})
    write(site, {"index.html": "", "404.html": "", "extra/index.html": ""})
    pages = [Page(None, "a", "index.md"), Page(None, "b", "made.md")]
    assert wrong_pages(docs, site, pages) == [
        "made.md is in the nav, and no script wrote it",
        "extra.md is in docs_build, and the nav does not list it",
        "package.pdf is in docs_build, and it is no part of a site",
        "the site has no made/index.html",
        "the site has extra/index.html, which no page of the nav makes",
    ]


def test_each_public_name_has_a_page_of_the_reference(reference: ModuleType) -> None:
    assert reference.problems() == []


def test_a_public_name_with_no_page_is_a_problem(reference: ModuleType) -> None:
    without = tuple(page for page in reference.PAGES if page.slug != "ratings")
    assert reference.problems(without) == [
        f"ferrule.quantities.{name} is public, and it has no page"
        for name in ("Amps", "HP", "VA", "Watts")
    ]


def test_a_fact_of_device_that_no_page_shows_is_a_problem(
    reference: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        Device, "__annotations__", {**Device.__annotations__, "wet": "ClassVar[bool]"}
    )
    monkeypatch.setattr(Device, "dry", lambda self: None, raising=False)
    assert reference.problems() == [
        f"Device.{name} is public, and the page device does not list it" for name in ("dry", "wet")
    ]


def test_a_docstring_may_name_only_what_a_reader_of_the_site_can_find(
    reference: ModuleType,
) -> None:
    text = "currents.py ferrule.mount `ferrule.data.with_tolerances()` `carets.place()` `voltage()`"
    assert reference.internal_names(text) == [
        *("carets.place()", "currents.py", "ferrule.data.with_tolerances()", "ferrule.mount"),
        "voltage()",
    ]
    text = "`ferrule.toml` ferrule.hardware.generic ferrule.parts. `define()` `.pin()` `super().__init__()`"
    assert reference.internal_names(text) == []


def test_the_check_on_the_page_about_checks_works(reference: ModuleType, tmp_path: Path) -> None:
    (page,) = (page for page in reference.PAGES if page.slug == "checks")
    code = page.intro.split("```python\n")[1].split("```")[0]
    drawing = f"""\
from ferrule import *
{code}
with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    fan = PurgeFan("FAN1", "Purge")%s
with Sheet("Fan"):
    with power(L, ret=N):
        load(fan)
"""
    found = {}
    for name, rest in {"off": '.spare("X1", "X2")', "on": '.pin({"X1": L, "X2": N})'}.items():
        path = tmp_path / f"{name}.py"
        path.write_text(drawing % rest, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        found[name] = [one.message for one in built.findings if one.code == "purge-alarm"]
        assert built.errors == []
    assert found == {"off": ["the alarm of this fan has no power"], "on": []}
