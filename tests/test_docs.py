"""The examples of the user docs run, and the docs show what ferrule prints and draws.

The Python blocks of `docs/index.md` are one drawing file. So are those of `concepts.md`, and
those of `circuits.md`. The quickstart has a drawing with one mistake in its first block and the
corrected line in its second. `look.md` has one drawing, and each of its pictures is that
drawing with the settings of the `ferrule.toml` block just above the picture. The first block
of `testing.md` is a drawing, and the others are one file of tests.

Each picture in `docs/images` is one page that `ferrule lock` writes, cropped to its drawn corner
and without its links, because the docs have no file for the other pages. The lock command writes
all of them, so no picture says DRAFT.
After a change that moves something on these pages on purpose, write the pictures again:

    uv run python tests/test_docs.py
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tempfile
from difflib import ndiff
from pathlib import Path

import pytest
from prepare_docs import Page

import ferrule
from ferrule.cli import main
from ferrule.wirelist import wire_list

DOCS = Path(__file__).parent.parent / "docs"
INDEX = DOCS / "index.md"
QUICKSTART = DOCS / "getting-started" / "quickstart.md"
CONCEPTS = DOCS / "getting-started" / "concepts.md"
LOOK = DOCS / "getting-started" / "look.md"
CIRCUITS = DOCS / "getting-started" / "circuits.md"
TESTING = DOCS / "getting-started" / "testing.md"

# Each picture: the page of the docs that shows it, the file that `ferrule lock` writes, and the
# part of the page that the picture shows: its left, its top, its width and its height, in points.
PICTURES = {
    "index-horn.svg": (INDEX, "horn.page-2.svg", "0 0 654 125"),
    "quickstart-control.svg": (QUICKSTART, "pump.page-3.svg", "0 0 766 205"),
    "concepts-outputs.svg": (CONCEPTS, "conveyor.page-5.svg", "0 0 766 225"),
    "concepts-fan.svg": (CONCEPTS, "conveyor.page-6.svg", "0 0 766 355"),
    "concepts-chain.svg": (CONCEPTS, "conveyor.page-7.svg", "0 0 766 415"),
    "concepts-exhaust.svg": (CONCEPTS, "conveyor.page-8.svg", "0 0 766 310"),
    "concepts-blower.svg": (CONCEPTS, "conveyor.page-9.svg", "0 0 766 295"),
    "concepts-alarms.svg": (CONCEPTS, "conveyor.page-10.svg", "0 0 766 355"),
    "concepts-oven.svg": (CONCEPTS, "conveyor.page-11.svg", "0 0 766 225"),
    "concepts-ground.svg": (CONCEPTS, "conveyor.page-12.svg", "0 0 766 235"),
    "concepts-pump.svg": (CONCEPTS, "conveyor.page-13.svg", "0 0 766 280"),
    "concepts-strips.svg": (CONCEPTS, "conveyor.page-14.svg", "0 0 766 360"),
    "concepts-cable.svg": (CONCEPTS, "conveyor.page-15.svg", "0 0 766 235"),
    "concepts-device.svg": (CONCEPTS, "conveyor.page-16.svg", "0 0 766 290"),
    "concepts-picture.svg": (CONCEPTS, "conveyor.page-17.svg", "0 0 1224 792"),
    "circuits-transformer.svg": (CIRCUITS, "circuits.page-2.svg", "0 0 766 285"),
    "circuits-reversing.svg": (CIRCUITS, "circuits.page-3.svg", "0 0 766 245"),
    "circuits-reversing-control.svg": (CIRCUITS, "circuits.page-4.svg", "0 0 766 330"),
    "circuits-terminals.svg": (CIRCUITS, "circuits.page-5.svg", "0 0 766 340"),
    "circuits-estop.svg": (CIRCUITS, "circuits.page-6.svg", "0 0 766 445"),
    "circuits-valve.svg": (CIRCUITS, "circuits.page-7.svg", "0 0 766 165"),
    "circuits-controller.svg": (CIRCUITS, "circuits.page-8.svg", "0 0 766 255"),
    "testing-control.svg": (TESTING, "transfer.page-3.svg", "0 0 766 400"),
    "look-us.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-iec.svg": (LOOK, "lamp.page-2.svg", "0 0 420 710"),
    "look-horizontal.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-vertical.svg": (LOOK, "lamp.page-2.svg", "0 0 420 710"),
    "look-both.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-zones.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-lines.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-hundreds.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-wire-numbers.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    "look-ladder-start.svg": (LOOK, "lamp.page-2.svg", "0 0 790 226"),
    # The foot of the page, from the loads down to the title band.
    "look-upright-end.svg": (LOOK, "lamp.page-2.svg", "0 480 320 230"),
    "look-upright-start.svg": (LOOK, "lamp.page-2.svg", "0 0 320 230"),
    "look-landscape.svg": (LOOK, "lamp.page-2.svg", "0 0 792 612"),
    "look-letter.svg": (LOOK, "lamp.page-2.svg", "0 0 612 792"),
    "look-spares.svg": (LOOK, "lamp.page-3.svg", "0 0 790 145"),
    "look-no-spares.svg": (LOOK, "lamp.page-3.svg", "0 0 790 145"),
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
    if page == TESTING:
        return "transfer.py", blocks(TESTING, "python")[0]
    names = {
        INDEX: "horn.py",
        CONCEPTS: "conveyor.py",
        CIRCUITS: "circuits.py",
        LOOK: "lamp.py",
    }
    return names[page], "\n".join(blocks(page, "python"))


def settings_of(picture: str) -> str:
    """Return the ferrule.toml of *picture*.

    A picture of `look.md` has the block just above it. The other pages have the block of the
    quickstart.
    """
    if PICTURES[picture][0] == LOOK:
        return looks()[picture]
    (style,) = blocks(QUICKSTART, "toml")
    return style


def looks() -> dict[str, str]:
    """Return each picture of `look.md`, with the text of the ferrule.toml block just above it."""
    pairs = re.findall(
        r"^```toml\n([^`]*)^```\n\n!\[[^]]*\]\(\.\./images/([\w-]+\.svg)\)$",
        LOOK.read_text("utf-8"),
        re.M,
    )
    return {picture: style for style, picture in pairs}


def save(folder: Path, name: str, text: str, style: str | None = None) -> None:
    """Write the drawing *text* in *folder*, with the ferrule.toml *style*, or else that of the quickstart.

    The picture files of the docs go beside it, for a `show=` that lists one.
    """
    for file in (DOCS / "images").glob("*.png"):
        shutil.copy(file, folder)
    (folder / name).write_text(text, encoding="utf-8")
    if style is None:
        (style,) = blocks(QUICKSTART, "toml")
    (folder / "ferrule.toml").write_text(style, encoding="utf-8")


def picture(folder: Path, name: str) -> str:
    """Return the picture *name*, cropped from the page that `ferrule lock` wrote in *folder*, without links."""
    _, page, crop = PICTURES[name]
    width, height = (int(n) for n in crop.split()[2:])
    text, count = re.subn(
        r'width="[\d.]+in" height="[\d.]+in" viewBox="0 0 [\d.]+ [\d.]+"',
        f'width="{width}pt" height="{height}pt" viewBox="{crop}"',
        (folder / page).read_text(encoding="utf-8"),
    )
    assert count == 1, "the opening tag of the page has changed"
    return re.sub(r"\s*<a href=.*?</a>", "", text, flags=re.S)


def test_the_steps_of_the_quickstart_work_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    page = QUICKSTART.read_text("utf-8")
    monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    run = "uv run ferrule "
    steps = [s.removeprefix(run).split() for s in blocks(QUICKSTART, "bash") if s.startswith(run)]
    first, second, check, build, lock = steps
    assert "Type `Pump` as the name of the package, and press Enter at each other question." in page
    monkeypatch.setattr("sys.stdin", io.StringIO("Pump\n" + 5 * "\n"))
    assert main(first) == 0
    assert capsys.readouterr().out.endswith(f"\n    {run}{' '.join(second)}\n")
    comment, *lines = (tmp_path / "ferrule.toml").read_text("utf-8").splitlines(keepends=True)
    assert ["".join(lines)] == blocks(QUICKSTART, "toml")
    # The comment links to a page of the docs site.
    assert comment.startswith("# ") and comment.endswith(
        " https://pyrung.com/ferrule/getting-started/look/\n"
    )

    # The first drawing has a cover and one page.
    assert main(second) == 0
    assert capsys.readouterr().out.startswith("0 errors, 0 warnings.\n")
    assert {path.name for path in tmp_path.glob("*.svg")} == {"pump.page-1.svg", "pump.page-2.svg"}

    before, after = blocks(QUICKSTART, "text")
    (tmp_path / "pump.py").write_text(blocks(QUICKSTART, "python")[0], encoding="utf-8")
    assert main(check) == 1
    assert capsys.readouterr().out == before
    (tmp_path / "pump.py").write_text(corrected(), encoding="utf-8")
    assert main(check) == 0
    assert capsys.readouterr().out.splitlines()[-1] == after.strip()

    assert main(build) == 0
    pages = sorted(tmp_path.glob("pump.page-*.svg"))
    assert pages
    assert "Each page and `pump.wires.csv` say DRAFT" in page
    assert "DRAFT: " in (tmp_path / "pump.wires.csv").read_text("utf-8").splitlines()[0]
    assert all(">DRAFT<" in path.read_text("utf-8") for path in pages)
    assert not (tmp_path / "pump.ferrule.lock").exists()
    assert main(lock) == 0
    files = [*pages, *tmp_path.glob("pump.*.csv")]
    assert not any("DRAFT" in path.read_text("utf-8") for path in files)
    assert (tmp_path / "pump.ferrule.lock").exists()
    drawn = "quickstart-control.svg"
    assert picture(tmp_path, drawn) == (DOCS / "images" / drawn).read_text(encoding="utf-8")


def test_the_concepts_page_shows_what_print_shows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name, text = drawing_of(CONCEPTS)
    save(tmp_path, name, text)
    main(["check", str(tmp_path / name)])
    shown, _ = blocks(CONCEPTS, "text")
    assert capsys.readouterr().out.startswith(shown)


def test_the_motor_type_of_the_concepts_page_gets_the_current_of_a_winding(tmp_path: Path) -> None:
    own, six, *_ = (x for x in blocks(CONCEPTS, "python") if "(Device)" in x or "(Motor" in x)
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


@pytest.mark.parametrize(
    "page", [INDEX, QUICKSTART, CONCEPTS, CIRCUITS, TESTING], ids=lambda page: page.stem
)
def test_the_drawing_of_each_page_builds(
    page: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    name, text = drawing_of(page)
    save(tmp_path, name, text)
    assert main(["lock", "--strict", name]) == 0, capsys.readouterr().out
    written = {path.name for path in tmp_path.iterdir()}
    # Each file that the page says ferrule writes.
    named = re.findall(rf"`({name.removesuffix('.py')}\.[\w-]+\.\w+)`", page.read_text("utf-8"))
    assert set(named) <= written
    # The page shows entries of the lock.
    lock = ((tmp_path / name).with_suffix(".ferrule.lock")).read_text(encoding="utf-8").splitlines()
    shown = [text for text in blocks(page, "toml") if text.startswith("[wires]")]
    assert {line for text in shown for line in text.splitlines()} <= {*lock}
    for drawn, (shown_on, _, _) in PICTURES.items():
        if shown_on == page:
            kept = (DOCS / "images" / drawn).read_text(encoding="utf-8")
            assert kept == picture(tmp_path, drawn), "run `uv run python tests/test_docs.py`"


def test_the_list_of_work_after_a_deleted_relay(tmp_path: Path) -> None:
    name, text = drawing_of(CONCEPTS)
    save(tmp_path, name, text)
    lock = (tmp_path / name).with_suffix(".ferrule.lock")
    assert main(["lock", str(tmp_path / name)]) == 0
    before = lock.read_text(encoding="utf-8").splitlines()
    _, rows = blocks(CONCEPTS, "text")
    # The page leaves out the declaration of CR1 and shows the sheet with the edit.
    text = re.sub(r"^ *stop_relay .*\n", "", text, flags=re.M)
    text = re.sub(r'^with Sheet\("Outputs"\):\n(    .*\n)+', lambda _: rows, text, flags=re.M)
    (tmp_path / name).write_text(text, encoding="utf-8")
    assert main(["lock", str(tmp_path / name)]) == 0
    after = lock.read_text(encoding="utf-8").splitlines()
    changed = [line for line in ndiff(before, after) if line[0] in "+-"]
    (shown,) = blocks(CONCEPTS, "diff")
    assert sorted(shown.splitlines()) == sorted(line[0] + line[2:] for line in changed)


def test_the_tests_of_the_testing_page_pass_and_one_fails_as_it_shows(tmp_path: Path) -> None:
    drawing, *tests = blocks(TESTING, "python")
    (tmp_path / "transfer.py").write_text(drawing, encoding="utf-8")
    (tmp_path / "test_transfer.py").write_text("\n\n".join(tests), encoding="utf-8")
    # The page describes this test in a sentence, and shows what pytest prints for it.
    fails = """
from ferrule import Panel
import transfer
from transfer import mode, pump, start
def test_fails():
    with Panel(transfer) as panel:
        panel.set(mode.hand)
        panel.press(start)
        assert not panel.on(pump)
"""
    (tmp_path / "test_fails.py").write_text(fails, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert "= 1 failed, 4 passed in " in run.stdout, run.stdout
    # The page leaves out the E in front of each line, and the margin.
    printed = [line[1:].strip() for line in run.stdout.splitlines() if line.startswith("E ")]
    (shown,) = blocks(TESTING, "text")
    assert printed == [line.strip() for line in shown.splitlines()]


def test_each_ferrule_toml_of_the_look_page_has_a_picture() -> None:
    page = LOOK.read_text("utf-8")
    assert list(looks()) == [
        name for name, (shown_on, _, _) in PICTURES.items() if shown_on == LOOK
    ]
    assert list(looks()) == re.findall(r"\(\.\./images/([\w-]+\.svg)\)", page)
    assert len(looks()) == len(blocks(LOOK, "toml"))
    assert len(set(looks().values())) == len(looks())


@pytest.mark.parametrize("drawn", [name for name in PICTURES if PICTURES[name][0] == LOOK])
def test_each_picture_of_the_look_page_has_the_settings_above_it(
    drawn: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    name, text = drawing_of(LOOK)
    save(tmp_path, name, text, settings_of(drawn))
    assert main(["lock", "--strict", name]) == 0, capsys.readouterr().out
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


@pytest.mark.parametrize(
    "page", [INDEX, QUICKSTART, CONCEPTS, LOOK, CIRCUITS, TESTING], ids=lambda page: page.stem
)
def test_each_link_to_a_file_works(page: Path) -> None:
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", page.read_text("utf-8"))
    assert links
    for link in links:
        assert link.startswith("https://") or (page.parent / link).exists(), link


def test_the_rows_and_the_tests_of_the_readme_are_those_of_the_quickstart(tmp_path: Path) -> None:
    rows, tests = blocks(DOCS.parent / "README.md", "python")
    drawing = corrected()
    assert rows == drawing[drawing.index('with Sheet("Power")') :]
    (tmp_path / "test_pump.py").write_text(tests, encoding="utf-8")

    def run(text: str) -> str:
        (tmp_path / "pump.py").write_text(text, encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]
        return subprocess.run(command, cwd=tmp_path, capture_output=True, text=True).stdout

    assert "= 2 passed in " in run(drawing)
    # The README says that only the first test sees a seal-in contact that is left out.
    without = drawing.replace("Or(start, pump_starter.aux)", "start")
    assert without != drawing
    (tmp_path / "pump.py").write_text(without, encoding="utf-8")
    built = ferrule.build(ferrule.record(tmp_path / "pump.py"))
    assert [f for f in built.findings if f.level != "info"] == []
    printed = run(without)
    assert "= 1 failed, 1 passed in " in printed
    assert "FAILED test_pump.py::test_the_pump_runs_until_someone_stops_it" in printed


def test_the_readme_links_to_pages_and_files_that_exist() -> None:
    """PyPI shows the README of the release, and a relative link goes nowhere there."""
    root = DOCS.parent
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", (root / "README.md").read_text("utf-8"))
    assert [link for link in links if not link.startswith("https://")] == []
    ours = re.compile(
        r"https://(?:github\.com/ssweber/ferrule/blob|raw\.githubusercontent\.com/ssweber/ferrule)/main/(.+)"
    )
    files = [found[1] for link in links if (found := ours.fullmatch(link))]
    assert files
    assert [file for file in files if not (root / file).is_file()] == []
    # The nav of mkdocs.yml decides which pages are on the site.
    nav = re.findall(r": (\S+\.md)$", (root / "mkdocs.yml").read_text("utf-8"), re.MULTILINE)
    site = {f"https://pyrung.com/ferrule/{Page(None, '', path).address}" for path in nav}
    pages = [link for link in links if "pyrung.com/" in link]
    assert pages
    assert [page for page in pages if page not in site] == []


if __name__ == "__main__":
    for drawn, (shown_on, _, _) in PICTURES.items():
        with tempfile.TemporaryDirectory() as folder:
            file, text = drawing_of(shown_on)
            save(Path(folder), file, text, settings_of(drawn))
            main(["lock", str(Path(folder) / file), "--concise"])
            (DOCS / "images" / drawn).write_text(
                picture(Path(folder), drawn), encoding="utf-8", newline="\n"
            )
