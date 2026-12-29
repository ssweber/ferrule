"""The PDF of the package: `ferrule.pdf`, and the file that `ferrule build` writes.

pypdf reads each file back in strict mode, so a wrong place in the table of
the objects is an error.
"""

from __future__ import annotations

import math
import re
from functools import cache
from io import BytesIO
from pathlib import Path

import pytest
import test_shapes as shapes
from pypdf import PdfReader
from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS
from pypdf.generic import Destination

import ferrule
from ferrule import fonts
from ferrule.cli import main
from ferrule.data import rows
from ferrule.grid.page import draw, package
from ferrule.pdf import missing, pdf
from ferrule.scene import (
    Arc,
    Box,
    Circle,
    Font,
    Group,
    Item,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Shape,
    Text,
)
from ferrule.strokes import num
from ferrule.style import PRESETS, Style
from ferrule.svg import svg

EXAMPLES = Path(__file__).parent.parent / "examples"

# Each character that the PDF takes from the font Symbol, with its code and its width.
SYMBOL = rows("corefonts", "symbol")


def read(data: bytes) -> PdfReader:
    return PdfReader(BytesIO(data), strict=True)


def content(shape: Item, style: Style | None = None, *, fit: bool = False) -> list[str]:
    """Return the operators that draw *shape* alone on a page, after the two that set up the page."""
    data = pdf([("1", Scene(100, 50, (shape,), fit_dashes=fit))], "T", style or PRESETS["us"])
    stream = read(data).pages[0].get_contents()
    assert stream is not None
    lines = stream.get_data().decode("ascii").splitlines()
    assert lines[0] == "1 0 0 -1 0 50 cm"
    return lines[2:]


def placed_texts(scene: Scene | Group) -> list[Text]:
    """Return each text of *scene* with its place, in drawing order."""
    found: list[Text] = []
    for item in scene.items:
        if isinstance(item, Group):
            found += placed_texts(item)
        elif isinstance(item, Text):
            found.append(item)
    return found


def texts(scene: Scene | Group) -> list[str]:
    """Return each text of *scene*, in drawing order."""
    return [text.text for text in placed_texts(scene)]


@cache
def package_of(example: str, name: str) -> tuple[list[tuple[str, Scene]], str, bytes]:
    """Return the bookmark and the scene of each page of *example*, its title, and its PDF."""
    style = PRESETS[name]
    built = ferrule.build(ferrule.record(EXAMPLES / example / f"{example}.py"))
    pages = [(f"{p.label} {p.title}", draw(built, p)) for p in package(built, style).pages]
    return pages, built.project, pdf(pages, built.project, style)


WHOLE = [(example, name) for example in ("pump", "tumbler") for name in PRESETS]


@pytest.mark.parametrize(("example", "name"), WHOLE)
def test_the_file_has_each_page_in_order_with_its_size_and_bookmark(
    example: str, name: str
) -> None:
    pages, title, data = package_of(example, name)
    reader = read(data)
    assert reader.metadata is not None and reader.metadata.title == title
    assert [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages] == [
        (scene.width, scene.height) for _, scene in pages
    ]
    marks = [mark for mark in reader.outline if isinstance(mark, Destination)]
    assert [mark.title for mark in marks] == [bookmark for bookmark, _ in pages]
    assert [reader.get_destination_page_number(mark) for mark in marks] == list(range(len(pages)))


@pytest.mark.parametrize(("example", "name"), WHOLE)
def test_a_reader_finds_each_text_of_a_page(example: str, name: str) -> None:
    """The texts come out in drawing order, turned ones included, and the θ of a temperature switch too."""
    pages, _, data = package_of(example, name)
    for (_, scene), page in zip(pages, read(data).pages, strict=True):
        found: list[str] = []

        def visit(text: str, *_: object, found: list[str] = found) -> None:
            found.append(text)

        page.extract_text(visitor_text=visit)
        assert "".join("".join(found).split()) == "".join("".join(texts(scene)).split())


def widths(data: bytes) -> list[list[float]]:
    """Return the width of each text on each page of *data*, as a reader works it out.

    The file states the widths of Helvetica. It states none for Symbol, so
    those come from pypdf's copy of Adobe's metrics.
    """
    adobe = CORE_FONT_METRICS["Symbol"].character_widths
    symbol = {row["code"]: adobe[row["char"]] for row in SYMBOL if row["char"] in adobe}
    found: list[list[float]] = []
    for page in read(data).pages:
        stated = page["/Resources"]["/Font"]  # ty: ignore[not-subscriptable]
        stream = page.get_contents()
        assert stream is not None
        found.append([])
        for line in stream.get_data().decode("ascii").splitlines():
            if not line.startswith("BT "):
                continue
            wide = 0.0
            for font, size, shown in re.findall(r"/(F\d) (\S+) Tf \(((?:\\.|[^\\)])*)\) Tj", line):
                codes = re.sub(
                    r"\\(\d{3}|.)", lambda m: chr(int(m[1], 8)) if m[1][1:] else m[1], shown
                )
                held = stated[f"/{font}"]
                for code in map(ord, codes):
                    if font == "F3":
                        wide += symbol[code] * float(size)
                    else:
                        wide += held["/Widths"][code - held["/FirstChar"]] * float(size)
            found[-1].append(wide / 1000)
    return found


def check_widths(pages: list[tuple[str, Scene]], data: bytes, style: Style) -> None:
    """Check that each text of *pages* is as wide in *data* as the placement counted, and has no two spaces."""
    for (_, scene), found in zip(pages, widths(data), strict=True):
        drawn = [text for text in placed_texts(scene) if text.text]
        assert [text.text for text in drawn] == [fonts.printed(text.text) for text in drawn]
        counted = [fonts.text_width(text.text, text.role, style) for text in drawn]
        assert found == pytest.approx(counted)


@pytest.mark.parametrize(("example", "name"), WHOLE)
def test_each_text_of_an_example_is_as_wide_as_the_page_counts(example: str, name: str) -> None:
    pages, _, data = package_of(example, name)
    check_widths(pages, data, PRESETS[name])


@pytest.mark.parametrize("name", PRESETS)
def test_each_text_of_a_composed_drawing_is_as_wide_as_the_page_counts(
    name: str, tmp_path: Path
) -> None:
    """The drawings are one in four of those of `tests/test_shapes.py`, and one with a temperature switch."""
    drawings = [shapes.drawing(rows) for rows in [*(shapes.SHAPES | shapes.SHEETS).values()][::4]]
    drawings.append(
        PANEL.format(text="50 °C ±5 µm, dopływ, čerpadlo").replace("LimitSwitch", "TempSwitch")
        + ROWS.replace("Doors", "θ ≤ 40 °C").replace("S1.no", "S1.nc")
    )
    path = tmp_path / "panel.py"
    marks = 0
    for text in drawings:
        path.write_text(text, encoding="utf-8")
        built = ferrule.build(ferrule.record(path))
        pages = [(p.label, draw(built, p)) for p in package(built, PRESETS[name]).pages]
        check_widths(pages, pdf(pages, "T", PRESETS[name]), PRESETS[name])
        marks += sum("θ" in text for _, scene in pages for text in texts(scene))
    assert marks == (2 if name == "iec" else 1)


def test_the_table_of_the_objects_names_the_place_of_each() -> None:
    _, _, data = package_of("pump", "us")
    start = int(data.rsplit(b"startxref\n", 1)[1].split()[0])
    table = data[start:].split(b"trailer")[0].splitlines(keepends=True)
    assert table[0] == b"xref\n"
    assert all(len(line) == 20 for line in table[2:])
    for number, line in enumerate(table[3:], 1):
        assert data[int(line[:10]) :].startswith(b"%d 0 obj\n" % number)


def test_the_same_scenes_give_the_same_bytes_with_no_date_and_no_id() -> None:
    pages, title, data = package_of("pump", "iec")
    assert pdf(pages, title, PRESETS["iec"]) == data
    assert not re.search(rb"/ID|/CreationDate|/ModDate", data)


# ── The shapes ────────────────────────────────────────────────────────


def test_each_shape_has_its_path_and_its_paint() -> None:
    us = PRESETS["us"]
    pen = [f"{us.pens.symbol.width:g} w", "0 J", "[] 0 d"]
    square = ((0, 0), (5, 0), (5, 5))
    shapes: dict[Shape, str] = {
        Line(0, 0, 10, 2.5): "0 0 m 10 2.5 l S",
        Polyline(square, "symbol"): "0 0 m 5 0 l 5 5 l S",
        Polygon(square): "0 0 m 5 0 l 5 5 l h S",
        Polygon(square, fill=True): "0 0 m 5 0 l 5 5 l h B",
        Rect(1, 2, 3, 4): "1 2 3 4 re S",
    }
    for shape, drawn in shapes.items():
        assert content(shape) == [*pen, drawn], shape


@pytest.mark.parametrize(("start", "end"), [(0, 90), (180, 360), (-90, 90), (30, 375)])
def test_an_arc_stays_on_its_circle(start: float, end: float) -> None:
    *_, line = content(Arc(50, 25, 20, start, end))
    assert line.endswith(" c S")
    numbers = [float(n) for n in re.findall(r"-?[\d.]+", line)]
    points = list(zip(numbers[::2], numbers[1::2], strict=True))
    turns = [math.radians(start), math.radians(end)]
    ends = [(50 + 20 * math.cos(t), 25 + 20 * math.sin(t)) for t in turns]
    assert points[0] == pytest.approx(ends[0], abs=0.01)
    assert points[-1] == pytest.approx(ends[1], abs=0.01)
    swept = 0.0
    for n in range(0, len(points) - 1, 3):
        a, b, c, d = points[n : n + 4]
        middle = [(p + 3 * q + 3 * r + s) / 8 for p, q, r, s in zip(a, b, c, d, strict=True)]
        assert math.dist(middle, (50, 25)) == pytest.approx(20, abs=0.02)
        turn = math.atan2(d[1] - 25, d[0] - 50) - math.atan2(a[1] - 25, a[0] - 50)
        swept += math.degrees(turn) % 360
    assert swept == pytest.approx(end - start, abs=0.2)


def test_a_circle_closes_and_a_dot_is_filled() -> None:
    assert content(Circle(10, 10, 2.5))[-1].endswith(" h S")
    dot = content(Circle(10, 10, 2.5, fill=True))[-1]
    assert dot.startswith("12.5 10 m ") and dot.endswith(" 12.5 10 c h B")


@pytest.mark.parametrize("name", PRESETS)
def test_the_two_writers_end_join_and_dash_each_line_alike(name: str) -> None:
    style = PRESETS[name]
    caps = {"butt": "0 J", "round": "1 J", "square": "2 J"}
    bent = ((0, 13), (0, 0), (20, 0), (20, 13))
    for drawn, style_ in ((name, style), ("no look", Style())):
        for role, pen in style_.pens.items():
            shapes: tuple[Shape, ...] = (Line(0, 0, 0, 13, role), Polyline(bent, role))
            for shape in shapes:
                for fit in (False, True):
                    page = svg(Scene(100, 50, (shape,), fit_dashes=fit), style_)
                    rule = re.search(rf"^\.{role}\{{(.*)\}}$", page, re.M)
                    assert rule is not None
                    # The style of the line itself comes last, and it overrides its role's rule.
                    own = re.search(r' style="(.*)"', page)
                    said = dict(re.findall(r"([\w-]+)=\"([^\"]*)\"", page.splitlines()[1]))
                    stated = rule[1] + (f";{own[1]}" if own else "")
                    said |= dict(each.split(":") for each in stated.split(";"))
                    width, cap, dashes, _ = content(shape, style_, fit=fit)
                    assert width == f"{said['stroke-width']} w", (drawn, role)
                    assert cap == caps[said["stroke-linecap"]], (drawn, role)
                    assert dashes == f"[{said.get('stroke-dasharray', '')}] 0 d", (drawn, role)
                    assert (pen.dash is None) == (dashes == "[] 0 d")


def test_the_pen_is_stated_again_only_when_it_changes() -> None:
    wire, link = Line(0, 0, 9, 0, "line"), Line(0, 5, 9, 5, "link")
    scene = Scene(100, 50, (wire, wire, link, Text(0, 0, "A", "tag"), link, wire))
    stream = read(pdf([("1", scene)], "T", PRESETS["us"])).pages[0].get_contents()
    assert stream is not None
    lines = stream.get_data().decode("ascii").splitlines()
    assert sum(line.endswith(" d") for line in lines) == 3
    assert sum(line.endswith(" J") for line in lines) == 3


# ── The texts ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("bold", [False, True])
def test_the_file_states_the_widths_that_placed_the_texts(bold: bool) -> None:
    style = PRESETS["us"]
    page = read(pdf([("1", Scene(9, 9))], "T", style)).pages[0]
    font = page["/Resources"]["/Font"]["/F2" if bold else "/F1"]  # ty: ignore[not-subscriptable]
    assert font["/BaseFont"] == ("/Helvetica-Bold" if bold else "/Helvetica")
    assert font["/FontDescriptor"]["/FontName"] == font["/BaseFont"]
    role: Font = "title" if bold else "note"
    assert style.types[role].bold == bold
    chars = [row["char"] for row in rows("helvetica", "widths")]
    for char in chars:
        stated = font["/Widths"][char.encode("cp1252")[0] - 32]
        assert stated == fonts.advance(char, bold), char
        # A space alone and a soft hyphen print nothing, so a text of only one has no width.
        wide = fonts.space(role, style) if char == " " else fonts.text_width(char, role, style)
        if char != "\xad":
            assert stated * style.types[role].size / 1000 == pytest.approx(wide), char


@pytest.mark.parametrize("anchor", ["start", "middle", "end"])
@pytest.mark.parametrize("angle", [0, -90, 90, 30])
def test_a_text_covers_the_box_that_placed_it(anchor: str, angle: float) -> None:
    style = PRESETS["us"]
    text = Text(50, 25, "OL1 (2)", "tag", anchor, angle)  # ty: ignore[invalid-argument-type]
    (line,) = content(text)
    assert line.endswith(f"/F2 {style.types.tag.size:g} Tf (OL1 \\(2\\)) Tj ET")
    a, b, c, d, x, y = (float(n) for n in line.split(" Tm ")[0].removeprefix("BT ").split())
    # The letters stand upright on a page that is turned over, and read along the angle.
    assert (c, d) == pytest.approx((b, -a))
    assert math.degrees(math.atan2(b, a)) == pytest.approx(angle, abs=1e-3)
    width = fonts.text_width(text.text, "tag", style)
    back = {"start": 0, "middle": width / 2, "end": width}[anchor]
    assert (x + back * a, y + back * b) == pytest.approx((50, 25), abs=0.01)


def test_each_character_of_the_encoding_and_of_symbol_comes_back() -> None:
    chars = [row["char"] for row in rows("helvetica", "widths")]
    greek = [row["char"] for row in SYMBOL]
    assert {"θ", "Ω", "μ", "Δ", "≤", "→", "″"} <= set(greek)
    assert missing(Scene(9, 9, (Text(0, 0, "".join([*chars, *greek]), "tag"),))) == ""
    plain = "50 °C ±5 % é µ"
    scene = Scene(400, 50, (Text(5, 20, plain, "tag"), Text(5, 40, "θ ≤ 40", "mark")))
    found = read(pdf([("1", scene)], "T")).pages[0].extract_text()
    assert found.splitlines() == [plain, "θ ≤ 40"]


@pytest.mark.parametrize("role", ["note", "tag"])
def test_a_letter_that_windows_1252_lacks_prints_in_helvetica(role: Font) -> None:
    """The file states the widths of pypdf's copy of Adobe's metrics, and a reader finds each letter."""
    style = PRESETS["us"]
    font = "Helvetica-Bold" if style.types[role].bold else "Helvetica"
    adobe = dict(CORE_FONT_METRICS[font].character_widths)
    # The Romanian letters are printed with the glyphs that Adobe lists for Ţ and ţ.
    adobe |= {"Ț": adobe["Ţ"], "ț": adobe["ţ"]}
    letters = "".join(fonts.letters())
    assert set("łŁčČężźśńőűřůěşğıİțȚ") <= set(letters)
    # These are all the characters of Helvetica that no other font of the file has.
    others = {char for char in adobe if len(char) == 1 and not char.encode("cp1252", "ignore")}
    assert others - {row["char"] for row in SYMBOL} - set("\u2215\uf6c3") <= set(letters)
    for start in range(0, len(letters), 20):
        chars = letters[start : start + 20]
        scene = Scene(900, 50, (Text(5, 20, chars, role),))
        assert missing(scene) == ""
        data = pdf([("1", scene)], "T", style)
        assert read(data).pages[0].extract_text() == chars
        wide = sum(adobe[char] for char in chars) * style.types[role].size / 1000
        assert widths(data) == [[pytest.approx(wide)]]
        assert fonts.text_width(chars, role, style) == pytest.approx(wide)


def test_the_font_of_the_letters_names_each_by_its_glyph() -> None:
    page = read(pdf([("1", Scene(99, 50, (Text(5, 20, "Dopływ", "note"),)))], "T")).pages[0]
    font = page["/Resources"]["/Font"]["/F4"]  # ty: ignore[not-subscriptable]
    assert font["/BaseFont"] == "/Helvetica"
    first, *glyphs = font["/Encoding"]["/Differences"]
    assert first == font["/FirstChar"] == 33
    assert font["/LastChar"] == 32 + len(glyphs) == 32 + len(font["/Widths"]) < 256
    stream = page.get_contents()
    assert stream is not None
    code = 33 + glyphs.index("/lslash")
    assert f"/F4 7 Tf ({chr(code)}) Tj" in stream.get_data().decode("ascii")


def test_a_reader_finds_each_letter_and_sign_of_symbol() -> None:
    codes = {row["char"]: row["code"] for row in SYMBOL}
    # Two characters can share a code, such as Δ and the sign of an increment. The first counts.
    first = {code: min(c for c in codes if codes[c] == code) for code in codes.values()}
    assert first[codes["Δ"]] == "Δ"
    for start in range(0, len(first), 20):
        chars = "".join(list(first.values())[start : start + 20])
        page = read(pdf([("1", Scene(900, 50, (Text(5, 20, chars, "tag"),)))], "T")).pages[0]
        assert page.extract_text() == chars


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("A   B", "A B"),
        (" lead ", "lead"),
        ("two\n\tlines", "two lines"),
        ("soft\xadhyphen", "softhyphen"),
        ("no\xa0break", "no\\240break"),
        ("", ""),
    ],
)
def test_a_text_has_the_spaces_that_a_browser_shows(text: str, shown: str) -> None:
    (line,) = content(Text(50, 25, text, "tag", "middle"))
    assert (f"({shown}) Tj" in line) == bool(shown)
    width = fonts.text_width(shown.replace("\\240", "\xa0"), "tag", PRESETS["us"])
    assert fonts.text_width(text, "tag", PRESETS["us"]) == width
    assert float(line.split()[5]) == pytest.approx(50 - width / 2, abs=0.01)


def test_a_line_through_no_points_draws_nothing() -> None:
    assert content(Group(("part",), (Polyline((), "symbol"), Polygon((), "symbol")))) == []


@pytest.mark.parametrize("role", ["mark", "note", "title"])
def test_a_character_of_symbol_is_as_wide_on_the_page_as_in_the_font(role: Font) -> None:
    """pypdf has its own copy of Adobe's widths of Symbol. A regular text and a bold one have the same."""
    adobe = CORE_FONT_METRICS["Symbol"].character_widths
    size = PRESETS["iec"].types[role].size
    wide = {
        row["char"]: fonts.text_width(row["char"], role, PRESETS["iec"]) * 1000 / size
        for row in SYMBOL
    }
    assert wide["θ"] == pytest.approx(521)
    checked = {char: width for char, width in adobe.items() if char in wide}
    assert len(checked) > 100
    assert {char: wide[char] for char in checked} == pytest.approx(checked)


def test_a_greek_letter_is_centered_by_its_own_width() -> None:
    (line,) = content(Text(50, 25, "θ", "mark", "middle"))
    size = PRESETS["us"].types.mark.size
    (row,) = [row for row in SYMBOL if row["char"] == "θ"]
    assert float(line.split()[5]) == pytest.approx(50 - row["width"] * size / 2000, abs=0.01)
    assert line.endswith(f"/F3 {size:g} Tf (q) Tj ET")


def test_a_character_that_no_font_of_the_file_has_prints_as_a_question_mark() -> None:
    text = Text(0, 0, "Türöffner 開閉 Ж", "tag")
    assert missing(Scene(9, 9, (Group(("part",), (text,)),))) == "開閉Ж"
    (line,) = content(text)
    assert "(T\\374r\\366ffner ?? ?) Tj" in line


def test_a_line_break_and_a_combined_letter_print_as_in_the_svg() -> None:
    (line,) = content(Text(0, 0, "a\tb\ne\u0301 \u2126", "tag"))
    assert "(a b \\351 ) Tj /F3" in line and line.endswith("(W) Tj ET")


def test_a_title_may_hold_any_character() -> None:
    title, marks = "Türöffner (開閉)", ["2 Größe", "3 (a\\b)", "4"]
    reader = read(pdf([(mark, Scene(9, 9)) for mark in marks], title))
    assert reader.metadata is not None and reader.metadata.title == title
    assert [m.title for m in reader.outline if isinstance(m, Destination)] == marks


def test_a_page_leaves_out_what_only_a_browser_uses() -> None:
    line = Line(0, 0, 9, 0)
    group = Group(("part",), (line,), (("part", "K1"),), Box(0, 0, 20, 10))
    assert content(group) == content(line)


# ── The file that `ferrule build` writes ──────────────────────────────

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    S1 = LimitSwitch("S1", "{text}")
    R1 = ControlRelay("R1").spare("contact")
"""
ROWS = """\
with Sheet("Doors"):
    with power(P, ret=N):
        with wire(S1.no): load(R1)
"""


def write(folder: Path, text: str = "Door", rows: str = ROWS) -> Path:
    path = folder / "panel.py"
    path.write_text(PANEL.format(text=text) + rows, encoding="utf-8")
    return path


def test_build_writes_the_same_file_twice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["build", str(write(tmp_path))])
    target = tmp_path / "panel.package.pdf"
    assert f"Wrote {target}.\n" in capsys.readouterr().out
    first = target.read_bytes()
    reader = read(first)
    assert len(reader.pages) == len(list(tmp_path.glob("panel.page-*.svg")))
    assert "Doors" in reader.pages[0].extract_text()
    main(["build", str(tmp_path / "panel.py")])
    assert target.read_bytes() == first
    assert "panel.package.pdf" not in capsys.readouterr().out


def test_each_page_of_a_build_with_an_error_says_not_clean(tmp_path: Path) -> None:
    path = write(tmp_path, rows=ROWS.replace("load(R1)", "load(S1)"))
    assert main(["build", str(path)]) == 1
    pages = read((tmp_path / "panel.package.pdf").read_bytes()).pages
    assert pages
    assert all("NOT CLEAN: the build found" in page.extract_text() for page in pages)


def test_build_warns_about_a_character_that_the_pdf_lacks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, "Drzwi ł, дверь")
    for command in ("check", "build"):
        main([command, "--concise", str(path)])
        found = [line for line in capsys.readouterr().out.splitlines() if "pdf-character" in line]
        assert len(found) == 1
        assert (
            "warning[pdf-character]: on page 2, the fonts of the PDF lack д в е р ь, so" in found[0]
        )
    main(["check", str(write(tmp_path, "5 Ω, ł"))])
    assert "pdf-character" not in capsys.readouterr().out


def test_build_removes_the_pdf_when_no_page_is_left(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["build", str(write(tmp_path))])
    capsys.readouterr()
    own = tmp_path / "panel.pdf"
    own.write_bytes(b"the drawing that the user copies from")
    main(["build", str(write(tmp_path, rows=""))])
    target = tmp_path / "panel.package.pdf"
    assert f"Removed {target}. This drawing has no pages.\n" in capsys.readouterr().out
    assert not target.exists() and own.exists()


def test_the_pages_draw_when_the_build_cannot_read_the_tables_of_the_fonts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file with no table of the descriptors states no widths, because PDF wants both or neither."""
    monkeypatch.setattr("ferrule.pdf.rows", lambda file, table: [])
    monkeypatch.setattr("ferrule.fonts.symbols", dict)
    monkeypatch.setattr("ferrule.fonts.letters", dict)
    # The widths are cached, and the tests that follow need those of Symbol.
    monkeypatch.setattr("ferrule.fonts._widths", dict)
    assert missing(Scene(9, 9, (Text(0, 0, "ł θ é", "tag"),))) == "łθ"
    page = read(pdf([("1", Scene(99, 50, (Text(5, 20, "CR1", "tag"),)))], "T")).pages[0]
    assert page.extract_text() == "CR1"
    held = page["/Resources"]["/Font"]  # ty: ignore[not-subscriptable]
    assert sorted(held) == ["/F1", "/F2", "/F3"]
    font = held["/F1"]
    assert not {"/Widths", "/FirstChar", "/LastChar", "/FontDescriptor"} & set(font)


def test_a_value_halfway_between_two_hundredths_prints_the_same_after_a_rounding_error() -> None:
    """`sum()` rounds differently in Python 3.11 and in later versions."""
    for half in (399.025, 127.065, 433.815, 478.075):
        assert num(half - 1e-12) == num(half) == num(half + 1e-12)
    assert num(0.1234567, 6) == "0.123457"
