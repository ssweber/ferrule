"""The examples of the user docs run, and the docs show what ferrule prints and draws.

The Python blocks of `docs/index.md` are one drawing file, and so are those of
`concepts.md`. The quickstart has a drawing with one mistake in its first block and the
corrected line in its second.

Each picture in `docs/images` is one page that the build writes, cropped to its drawn corner
and without its links, because the docs have no file for the other pages.
After a change that moves something on these pages on purpose, write the pictures again:

    uv run python tests/test_docs.py
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest

import ferrule
from ferrule.cli import main
from ferrule.wirelist import wire_list

DOCS = Path(__file__).parent.parent / "docs"
INDEX = DOCS / "index.md"
QUICKSTART = DOCS / "getting-started" / "quickstart.md"
CONCEPTS = DOCS / "getting-started" / "concepts.md"

# Each picture: the page of the docs that shows it, the file that the build writes, and the
# part of the page that the picture shows, in points from the top left corner.
PICTURES = {
    "index-horn.svg": (INDEX, "horn.page-2.svg", "0 0 654 125"),
    "quickstart-control.svg": (QUICKSTART, "pump.page-3.svg", "0 0 766 205"),
    "concepts-outputs.svg": (CONCEPTS, "conveyor.page-5.svg", "0 0 766 225"),
    "concepts-fan.svg": (CONCEPTS, "conveyor.page-6.svg", "0 0 766 355"),
    "concepts-exhaust.svg": (CONCEPTS, "conveyor.page-7.svg", "0 0 766 310"),
    "concepts-blower.svg": (CONCEPTS, "conveyor.page-8.svg", "0 0 766 295"),
    "concepts-alarms.svg": (CONCEPTS, "conveyor.page-9.svg", "0 0 766 355"),
    "concepts-oven.svg": (CONCEPTS, "conveyor.page-10.svg", "0 0 766 225"),
    "concepts-ground.svg": (CONCEPTS, "conveyor.page-11.svg", "0 0 766 235"),
    "concepts-pump.svg": (CONCEPTS, "conveyor.page-12.svg", "0 0 766 280"),
}

pytestmark = pytest.mark.skipif(not INDEX.exists(), reason="docs/ is not in the sdist")


def blocks(page: Path, language: str) -> list[str]:
    """Return the text of each fenced block of *language* on *page*, in order."""
    return re.findall(rf"^```{language}\n(.*?)^```$", page.read_text("utf-8"), re.M | re.S)


def corrected() -> str:
    """Return the quickstart's drawing file with its corrected line in place."""
    drawing, line = blocks(QUICKSTART, "python")
    name = line.split("=")[0]
    (old,) = [row for row in drawing.splitlines(keepends=True) if row.startswith(name)]
    return drawing.replace(old, line)


def drawing_of(page: Path) -> tuple[str, str]:
    """Return the file name and the text of the drawing that *page* ends up with."""
    if page == QUICKSTART:
        return "pump.py", corrected()
    name = "horn.py" if page == INDEX else "conveyor.py"
    return name, "\n".join(blocks(page, "python"))


def save(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(text, encoding="utf-8")
    (style,) = blocks(QUICKSTART, "toml")
    (folder / "ferrule.toml").write_text(style, encoding="utf-8")


def picture(folder: Path, name: str) -> str:
    """Return the picture *name*, cropped from the page that the build wrote in *folder*, without links."""
    _, page, crop = PICTURES[name]
    width, height = (int(n) for n in crop.split()[2:])
    text, count = re.subn(
        r'width="17in" height="11in" viewBox="0 0 1224 792"',
        f'width="{width}pt" height="{height}pt" viewBox="{crop}"',
        (folder / page).read_text(encoding="utf-8"),
    )
    assert count == 1, "the opening tag of the page has changed"
    return re.sub(r"\s*<a href=.*?</a>", "", text, flags=re.S)


def test_the_quickstart_shows_what_check_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    before, after = blocks(QUICKSTART, "text")

    save(tmp_path, "pump.py", blocks(QUICKSTART, "python")[0])
    assert main(["check", "pump.py"]) == 1
    assert capsys.readouterr().out == before

    save(tmp_path, "pump.py", corrected())
    assert main(["check", "pump.py"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == after.strip()


def test_the_concepts_page_shows_what_print_shows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name, text = drawing_of(CONCEPTS)
    save(tmp_path, name, text)
    main(["check", str(tmp_path / name)])
    (shown,) = blocks(CONCEPTS, "text")
    assert capsys.readouterr().out.startswith(shown)


def test_the_motor_type_of_the_concepts_page_gets_the_current_of_a_winding(tmp_path: Path) -> None:
    own, six, *_ = (x for x in blocks(CONCEPTS, "python") if "(Device)" in x or "(Motor)" in x)
    text = f"""from ferrule import *
from ferrule.hardware.generic import *
{own.split("with machine")[0]}
{six}
with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    KM = Contactor("KM", hp=0.5).spare("coil")
    M1 = SixLeadMotor("M1", hp=10, fla=14, volts="460vac").pin(Earth, PE)
with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(KM) as (u, v, w): ...
    M1.pin({{"U1": u, "V1": v, "W1": w, "U2": L2, "V2": L3, "W2": L1}})
"""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    (found,) = ferrule.build(ferrule.record(path)).errors
    assert found.message.startswith("KM is rated 0.5 hp, and it switches M1, which counts as 5.774")


@pytest.mark.parametrize("page", [INDEX, QUICKSTART, CONCEPTS], ids=lambda page: page.stem)
def test_the_drawing_of_each_page_builds(
    page: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    name, text = drawing_of(page)
    save(tmp_path, name, text)
    assert main(["build", "--strict", name]) == 0, capsys.readouterr().out
    written = {path.name for path in tmp_path.iterdir()}
    # Each file that the page says the build writes.
    named = re.findall(
        rf"`({name.removesuffix('.py')}\.[\w-]+\.\w+|ferrule\.lock)`", page.read_text("utf-8")
    )
    assert set(named) <= written
    for drawn, (shown_on, _, _) in PICTURES.items():
        if shown_on == page:
            kept = (DOCS / "images" / drawn).read_text(encoding="utf-8")
            assert kept == picture(tmp_path, drawn), "run `uv run python tests/test_docs.py`"


def test_the_concepts_page_says_which_wires_are_orange(tmp_path: Path) -> None:
    name, text = drawing_of(CONCEPTS)
    save(tmp_path, name, text)
    built = ferrule.build(ferrule.record(tmp_path / name))
    outside = {row.color: set[str]() for row in wire_list(built) if "ORG" in row.color}
    for row in wire_list(built):
        if row.color in outside:
            outside[row.color].add(" ".join(sorted((row.start, row.end))))
    # The feed from the other panel, and the horn and the beacon ahead of the main switch.
    assert outside == {
        "ORG": {"CR4:A1 F1", "L R5-8:13", "L R5-8:14", "AS1:A1 R5-8:9", "PL6:X1 R5-8:10"},
        "WHT/ORG": {"CR4:A2 FN", "AS1:A2 N", "N PL6:X2"},
    }


@pytest.mark.parametrize("page", [INDEX, QUICKSTART, CONCEPTS], ids=lambda page: page.stem)
def test_each_link_to_a_file_works(page: Path) -> None:
    links = re.findall(r"\]\(([^)#]+)\)", page.read_text("utf-8"))
    assert links
    for link in links:
        assert link.startswith("https://") or (page.parent / link).exists(), link


if __name__ == "__main__":
    for drawn, (shown_on, _, _) in PICTURES.items():
        with tempfile.TemporaryDirectory() as folder:
            file, text = drawing_of(shown_on)
            save(Path(folder), file, text)
            main(["build", str(Path(folder) / file), "--concise"])
            (DOCS / "images" / drawn).write_text(
                picture(Path(folder), drawn), encoding="utf-8", newline="\n"
            )
