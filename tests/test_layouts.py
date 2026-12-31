"""The drawings that another tool hands to a `show=`, such as a panel of dinrail.

The tests don't have dinrail. `STAND_IN` is a module `panel.py` whose objects
return what a panel and a door of dinrail 0.3.0 return.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from picture_files import png
from pypdf import PdfReader
from test_docs import CONCEPTS, blocks

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.findings import Finding
from ferrule.grid.page import Page, draw, package
from ferrule.layouts import Layout
from ferrule.pdf import pdf
from ferrule.picturerow import in_row
from ferrule.scene import Box, Image, Scene
from ferrule.shown import whole_room
from ferrule.style import PAPERS, PRESETS, STYLE
from ferrule.svg import svg

STAND_IN = """\
from types import SimpleNamespace

SVG = '<rect style="fill: #eee" x="0" y="0" width="9" height="9"/>\\n<text x="1" y="2">\\u2264 &amp; 5</text>'

class Panel:
    def __init__(self, width, height, *findings, **changes):
        self.fields = dict(
            width=width,
            height=height,
            svg=SVG,
            pdf="0 J [] 0 d\\nq 0.5 g 0 0 9 9 re f Q",
            pdf_resources="<< /Font << /F1 << /Type /Font >> >> >>",
            findings=tuple(SimpleNamespace(level=a, text=b, where=c) for a, b, c in findings),
            notes=("ferrule does not read this",),
        )
        self.fields |= changes

    def picture(self):
        return SimpleNamespace(**{k: v for k, v in self.fields.items() if v is not None})

"""
PANEL = 'panel = Panel(533.4, 635.0, ("warning", "the row is crowded", __file__ + ":3"))\n'
DOOR = "door = Panel(609.6, 762)\n"
SHOW = "from panel import door, panel\n"
SVG = "{http://www.w3.org/2000/svg}"
MM = 72 / 25.4
LETTER = replace(STYLE, sheet_size=PAPERS["letter"])


def record(folder: Path, text: str, layout: str = PANEL + DOOR) -> Any:
    (folder / "panel.py").write_text(STAND_IN + layout, encoding="utf-8")
    path = folder / "job.py"
    path.write_text(f"from ferrule import *\n{text}\n", encoding="utf-8")
    return ferrule.record(path)


def built_of(folder: Path, show: str = "[panel, door]", layout: str = PANEL + DOOR) -> BuiltProject:
    return ferrule.build(record(folder, f'{SHOW}with Sheet("S", show={show}): ...', layout))


def page_of(built: BuiltProject, style: Any = STYLE) -> Page:
    (page,) = package(built, style).pages
    return page


def findings(folder: Path, layout: str, show: str = "[panel]") -> list[Finding]:
    text = f'from panel import panel\nwith Sheet("S", show={show}): ...'
    return record(folder, text, layout).findings


# --- The page --------------------------------------------------------------------------------


@pytest.mark.parametrize("paper", PAPERS)
@pytest.mark.parametrize("name", PRESETS)
def test_a_panel_and_its_door_have_one_scale(tmp_path: Path, name: str, paper: str) -> None:
    style = replace(PRESETS[name], sheet_size=PAPERS[paper])
    panel, door = page_of(built_of(tmp_path), style).pictures
    room = whole_room(style)
    scale = panel.w / 533.4
    for image, (w, h) in ((panel, (533.4, 635.0)), (door, (609.6, 762.0))):
        assert (image.w, image.h) == pytest.approx((w * scale, h * scale))
        assert image.y + image.h / 2 == pytest.approx(room.y + room.h / 2)
    assert scale < MM and panel.x + panel.w < door.x
    # Nothing but the room stops them from being larger.
    gap = door.x - panel.x - panel.w
    assert room.h == pytest.approx(door.h) or room.w == pytest.approx(panel.w + gap + door.w)


def test_a_small_layout_prints_at_full_size(tmp_path: Path) -> None:
    built = built_of(tmp_path, layout="panel = Panel(50.8, 25.4)\ndoor = Panel(25.4, 76.2)\n")
    panel, door = page_of(built).pictures
    assert (panel.w, panel.h, door.w, door.h) == pytest.approx((144, 72, 72, 216))


ROOM = Box(0, 0, 1000, 600)


def test_layouts_beside_a_photo_keep_one_scale_and_the_photo_gets_the_height_of_the_row() -> None:
    # Two layouts that are 1500 and 750 high at full size, and a photo between them.
    first, photo, second = in_row(
        [(1200, 1500, 1500), (4000, 3000, 3000), (300, 750, 1500)], ROOM, 20
    )
    assert first.w / 1200 == pytest.approx(second.w / 300) == pytest.approx(second.h / 750)
    assert photo.h == pytest.approx(first.h) == pytest.approx(2 * second.h)
    assert first.x == pytest.approx(0) and second.x + second.w == pytest.approx(1000)


def test_a_large_photo_grows_past_layouts_at_full_size() -> None:
    first, photo, second = in_row([(90, 100, 100), (4000, 4000, 4000), (40, 50, 100)], ROOM, 20)
    assert (first.w, first.h, second.w, second.h) == pytest.approx((90, 100, 40, 50))
    assert (photo.w, photo.h) == pytest.approx((600, 600))


# A panel whose drawing comes with larger text. Each mm of text makes it WIDER mm wider, and it has
# room for text of up to MOST mm.
GROWS = """
class Grows(Panel):
    def __init__(self, wider, most=99.0, usual=5.0):
        super().__init__(600.0, 400.0)
        self.wider, self.most, self.usual = wider, most, usual

    def picture(self, text=None):
        self.fields["text"] = max(self.usual, min(text or 0, self.most))
        self.fields["width"] = 600.0 + self.wider * (self.fields["text"] - self.usual)
        return super().picture()
"""


def printed(image: Image) -> tuple[float, float]:
    """Return the scale of a layout, and the size that its text prints at, in points."""
    assert isinstance(image.picture, Layout) and image.picture.text
    scale = image.w / image.picture.width
    return scale, image.picture.text * scale


def test_a_layout_gets_text_of_11_points(tmp_path: Path) -> None:
    (panel,) = page_of(built_of(tmp_path, "[panel]", f"{GROWS}panel = door = Grows(0)\n")).pictures
    assert printed(panel)[1] == pytest.approx(11)


def test_a_layout_with_little_room_gets_the_text_that_fits(tmp_path: Path) -> None:
    layout = f"{GROWS}panel = door = Grows(0, most=8.0)\n"
    (panel,) = page_of(built_of(tmp_path, "[panel]", layout), LETTER).pictures
    assert isinstance(panel.picture, Layout) and panel.picture.text == 8
    assert printed(panel)[1] < 11


@pytest.mark.parametrize(("wider", "larger"), [(5, True), (100, False)])
def test_larger_text_stays_only_when_it_gains_more_than_the_panel_loses(
    tmp_path: Path, wider: int, larger: bool
) -> None:
    layout = f"{GROWS}panel = Grows({wider})\ndoor = Grows(0)\n"
    built = built_of(tmp_path, layout=layout)
    images = page_of(built, LETTER).pictures
    before = [each for each in built.sheets[0].pictures if isinstance(each, Layout)]
    assert [image.picture == each for image, each in zip(images, before, strict=True)] == (
        [not larger] * 2
    )
    # They have one scale and one size of text, whichever it is.
    first, second = (printed(image) for image in images)
    assert first == pytest.approx(second)


def test_text_that_is_large_enough_stays_as_it_is(tmp_path: Path) -> None:
    layout = f"{GROWS}panel = door = Grows(0, usual=60.0)\n"
    (panel,) = page_of(built_of(tmp_path, "[panel]", layout)).pictures
    assert isinstance(panel.picture, Layout) and panel.picture.text == 60


def test_a_layout_that_fails_with_larger_text_keeps_its_first_drawing(tmp_path: Path) -> None:
    layout = f"""{GROWS}
class Fails(Grows):
    def picture(self, text=None):
        return super().picture() if text is None else 1 / 0
panel = door = Fails(0)
"""
    built = built_of(tmp_path, "[panel]", layout)
    assert page_of(built).pictures[0].picture == built.sheets[0].pictures[0]
    assert not built.findings


def test_a_sheet_shows_a_layout_and_a_photo(tmp_path: Path) -> None:
    (tmp_path / "a.png").write_bytes(png(3000, 3000, 0, 1))
    panel, photo, door = page_of(built_of(tmp_path, '[panel, "a.png", door]')).pictures
    assert panel.h / 635 == pytest.approx(door.h / 762)
    assert photo.h == pytest.approx(door.h) and photo.w == pytest.approx(photo.h)


# --- The two files ---------------------------------------------------------------------------


def alone() -> Scene:
    """Return a page with a layout of 200 by 100 mm at half its size, on a rectangle at (10, 20)."""
    layout = Layout("panel", 200.0, 100.0, "<g>≤ &amp;</g>", "0 0 9 9 re f", "<< /Font << >> >>")
    return Scene(400, 300, pictures=(Image(10, 20, 100 * MM, 50 * MM, layout),))


def test_the_svg_has_the_text_of_the_layout_unchanged() -> None:
    text = svg(alone())
    (inner,) = ET.fromstring(text).findall(f"{SVG}svg")
    assert inner.attrib == {
        "x": "10",
        "y": "20",
        "width": "283.4646",
        "height": "141.7323",
        "viewBox": "0 0 200 100",
    }
    assert "\n<g>≤ &amp;</g>\n" in text


def test_the_pdf_has_the_text_of_the_layout_unchanged() -> None:
    page: Any = PdfReader(BytesIO(pdf([("1", alone())], "T")), strict=True).pages[0]
    (form,) = page["/Resources"]["/XObject"].values()
    form = form.get_object()
    assert form._data == b"0 0 9 9 re f"
    assert (form["/Subtype"], [*form["/BBox"]]) == ("/Form", [0, 0, 200, 100])
    assert form["/Resources"] == {"/Font": {}}
    place = re.findall(r"^q (.*) cm /P\d+ Do Q$", page.get_contents().get_data().decode(), re.M)
    a, b, c, d, e, f = map(float, place[0].split())
    # The operators of the page count down, so the layout is not turned over.
    assert (a, b, c, d, e, f) == pytest.approx((MM / 2, 0, 0, MM / 2, 10, 20), abs=1e-5)


def test_each_layout_in_the_pdf_has_its_own_fonts() -> None:
    """Two drawings can give two fonts the same name."""
    fonts = ("Helvetica", "Courier")
    images = [
        Image(
            10,
            20,
            30,
            30,
            Layout(font, 9, 9, "", "", f"<< /Font << /F1 << /BaseFont /{font} >> >> >>"),
        )
        for font in fonts
    ]
    scene = Scene(400, 300, pictures=tuple(images))
    page: Any = PdfReader(BytesIO(pdf([("1", scene)], "T")), strict=True).pages[0]
    forms = [form.get_object() for form in page["/Resources"]["/XObject"].values()]
    found = [form["/Resources"]["/Font"]["/F1"]["/BaseFont"] for form in forms]
    assert found == [f"/{font}" for font in fonts]


def test_two_builds_write_the_same_bytes_and_no_local_path(tmp_path: Path) -> None:
    record(tmp_path, f'{SHOW}with Sheet("S", show=[panel, door]): ...')
    outs = [tmp_path / "one", tmp_path / "two"]
    for out in outs:
        assert main(["build", str(tmp_path / "job.py"), "--out", str(out)]) == 0
    one, two = ({path.name: path.read_bytes() for path in out.iterdir()} for out in outs)
    assert one == two
    assert {"job.page-2.svg", "job.package.pdf"} <= {*one}
    assert not any(tmp_path.name.encode() in data for data in one.values())


def test_a_build_shows_the_layout_as_it_is_then(tmp_path: Path) -> None:
    assert page_of(built_of(tmp_path, "[door]")).pictures[0].picture.width == 609.6
    changed = built_of(tmp_path, "[door]", PANEL + "door = Panel(1000.0, 500.5)\n")
    assert page_of(changed).pictures[0].picture.width == 1000


def test_a_layout_on_two_sheets_is_in_the_pdf_once_and_reports_once(tmp_path: Path) -> None:
    sheets = 'with Sheet("A", show=[panel]): ...\nwith Sheet("B", show=[panel]): ...'
    project = record(tmp_path, SHOW + sheets)
    assert [f.message for f in project.findings] == ["the row is crowded"]
    built = ferrule.build(project)
    pages = [(page.label, draw(built, page)) for page in package(built).pages]
    assert pdf(pages, "T").count(b"/Subtype /Form") == 1


def test_the_built_project_says_which_layouts_a_sheet_shows(tmp_path: Path) -> None:
    (sheet,) = json.loads(json.dumps(built_of(tmp_path).as_dict()))["sheets"]
    assert sheet["show"] == []
    assert sheet["pictures"] == [
        {"name": "panel", "kind": "layout", "width": 533.4, "height": 635.0},
        {"name": "door", "kind": "layout", "width": 609.6, "height": 762},
    ]


# --- The findings ----------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["error", "warning", "info"])
def test_a_finding_of_the_layout_is_a_finding_of_the_build(
    tmp_path: Path, level: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    layout = f'panel = Panel(9, 9, ("{level}", "the rail is too short", __file__ + ":1"))\n'
    record(tmp_path, 'from panel import panel\nwith Sheet("S", show=[panel]): ...', layout)
    assert main(["check", "job.py"]) == (1 if level == "error" else 0)
    out = capsys.readouterr().out
    assert f"[layout] {level}\n  the rail is too short\n --> panel.py:1\n" in out
    assert "|  from types import SimpleNamespace\n" in out
    assert "does not read" not in out


def test_the_place_of_a_finding_is_a_full_path(tmp_path: Path) -> None:
    (found,) = findings(tmp_path, PANEL)
    assert Path(found.where.file) == tmp_path / "panel.py" and found.where.line == 3


READ = "ferrule can't read what panel.picture() returned: "
CORRECT = "correct picture(). `python -m pydoc ferrule.layouts` lists what it has to return"
SEE = "call panel.picture() in the file of the layout to see the whole error"
RANGE = "is not from 1 to 100000 mm"
# What the fields of the object are, and what the finding says about them.
FIELDS = {
    "width=None": "width is missing",
    "svg=None": "svg is missing",
    "pdf=None": "pdf is missing",
    "pdf_resources=None": "pdf_resources is missing",
    "findings=None": "findings is missing",
    "width=0": "width=0 is not above 0",
    "height=-5": "height=-5 is not above 0",
    "width=float('nan')": "width=nan is not a finite number",
    "height=float('inf')": "height=inf is not a finite number",
    "width='9'": "width='9' is not a number",
    "width=True": "width=True is not a number",
    "height=10**400": None,
    "height=10**308 * 5": None,
    "width=1e308": f"width=1e+308 {RANGE}",
    "width=1e9": f"width=1e+09 {RANGE}",
    "width=100001": f"width=100001 {RANGE}",
    "height=0.99": f"height=0.99 {RANGE}",
    "height=5e-324": f"height=4.94066e-324 {RANGE}",
    "text=-1": "text=-1 is not above 0",
    "text='6'": "text='6' is not a number",
    "svg=b''": "svg is not text",
    r"svg='<g>\ud800</g>'": r"svg has '\ud800', which UTF-8 can't hold",
    r"pdf='\u2264'": r"pdf has '\u2264', which ASCII can't hold",
    r"pdf_resources='\xe9'": r"pdf_resources has '\xe9', which ASCII can't hold",
    "findings='a'": "findings is not a list or a tuple",
    "findings=[5]": "findings[0].text is missing",
    "findings=[*Panel(9, 9, ('error', 'a', 'b:1'), ('fatal', 'a', 'b:1')).fields['findings']]": (
        "findings[1].level='fatal' is not error, warning or info"
    ),
    "findings=Panel(9, 9, ('error', 5, 'b:1')).fields['findings']": "findings[0].text is not text",
    "findings=Panel(9, 9, ('error', 'a', 'b')).fields['findings']": (
        "findings[0].where='b' is not a place such as \"panel.py:12\""
    ),
}


def layout_finding(folder: Path, layout: str) -> tuple[str, str]:
    """Return the message and the hint of the one finding about *layout*, and check that the build goes on."""
    project = record(folder, 'from panel import panel\nwith Sheet("S", show=[panel]): ...', layout)
    (found,) = project.findings
    assert (found.code, found.level) == ("layout", "error")
    assert (found.where.line, found.frames[0].token) == (3, "panel")
    assert main(["build", str(folder / "job.py"), "--out", str(folder / "out")]) == 1
    assert (folder / "out" / "job.package.pdf").exists()
    return found.message, found.hint


@pytest.mark.parametrize("fields", FIELDS)
def test_a_field_that_ferrule_cannot_use_is_a_finding_that_names_it(
    tmp_path: Path, fields: str
) -> None:
    layout = f"panel = Panel(9, 9)\npanel.fields |= dict({fields})\n"
    message, hint = layout_finding(tmp_path, layout)
    problem = FIELDS[fields]
    if problem is None:
        assert message.startswith(f"{READ}height=") and message.endswith(" is too large")
    else:
        assert message == READ + problem
    assert hint == CORRECT


@pytest.mark.parametrize("size", ["1, 1", "100000, 1", "1, 100000", "100000, 100000"])
@pytest.mark.parametrize("paper", PAPERS)
def test_the_largest_and_the_smallest_layout_have_a_size_on_each_page(
    tmp_path: Path, size: str, paper: str
) -> None:
    style = replace(STYLE, sheet_size=PAPERS[paper])
    built = built_of(tmp_path, "[panel]", f"panel = door = Panel({size})\n")
    scene = draw(built, page_of(built, style))
    (inner,) = ET.fromstring(svg(scene, style)).findall(f"{SVG}svg")
    assert float(inner.attrib["width"]) > 0 and float(inner.attrib["height"]) > 0
    page: Any = PdfReader(BytesIO(pdf([("1", scene)], "T", style)), strict=True).pages[0]
    (place,) = re.findall(r"^q (.*) cm /P\d+ Do Q$", page.get_contents().get_data().decode(), re.M)
    assert float(place.split()[0]) > 0 and float(place.split()[3]) > 0


BAD_TEXT = "class Odd(Exception):\n    def __str__(self): raise RuntimeError\n"
RAISES = {
    "an error": ("raise ValueError('no\\nrow')", "ValueError: no row"),
    "an error with no text": ("raise KeyError", "KeyError"),
    "an error whose text raises": ("raise Odd", "Odd"),
    "an exit": ("raise SystemExit(3)", "SystemExit: 3"),
    "a field that raises": (
        "return type('Given', (), {'width': property(lambda self: 1 / 0)})()",
        "ZeroDivisionError: division by zero",
    ),
}


@pytest.mark.parametrize("case", RAISES)
def test_a_picture_that_raises_is_a_finding(tmp_path: Path, case: str) -> None:
    body, problem = RAISES[case]
    layout = f"{BAD_TEXT}class Bad:\n    def picture(self): {body}\npanel = Bad()\n"
    assert layout_finding(tmp_path, layout) == (f"panel.picture() raised {problem}", SEE)


def test_a_picture_that_returns_nothing_is_a_finding(tmp_path: Path) -> None:
    layout = "class Bad:\n    def picture(self): ...\npanel = Bad()\n"
    assert layout_finding(tmp_path, layout) == (f"{READ}width is missing", CORRECT)


def test_ctrl_c_stops_the_build(tmp_path: Path) -> None:
    layout = "class Slow:\n    def picture(self): raise KeyboardInterrupt\npanel = Slow()\n"
    with pytest.raises(KeyboardInterrupt):
        findings(tmp_path, layout)


NO_PICTURE = "class Bare: ...\npanel = Bare()\n"
DINRAIL = "{0}.__module__ = 'dinrail._tree'\n"


@pytest.mark.parametrize(
    ("layout", "message", "hint"),
    [
        (
            NO_PICTURE,
            "not a strip, a cable, a device or a picture file",
            "list only strips, cables, devices and picture files in show=",
        ),
        (
            NO_PICTURE + DINRAIL.format("Bare"),
            "ferrule can't draw this object of dinrail",
            "list a panel or a door, and update dinrail to 0.3.0 or later",
        ),
        (
            "panel = Panel(9, 9, svg=None)\n" + DINRAIL.format("Panel"),
            f"{READ}svg is missing",
            "update ferrule and dinrail",
        ),
        *(
            (
                f"class Bare:\n    {body}\npanel = Bare()\n",
                "not a strip, a cable, a device or a picture file",
                "list only strips, cables, devices and picture files in show=",
            )
            for body in (
                "picture = property(lambda self: int('a'))",
                "picture = property(lambda self: exit())",
                "def __getattr__(self, name): return {}[name]",
                "picture = 5",
                "__module__ = None",
            )
        ),
    ],
    ids=[
        "another object",
        "an old dinrail",
        "a dinrail that ferrule can't read",
        "a picture that raises",
        "a picture that exits",
        "a dot that raises",
        "a picture that is no method",
        "a class with no module",
    ],
)
def test_an_object_that_ferrule_cannot_draw_says_what_to_do(
    tmp_path: Path, layout: str, message: str, hint: str
) -> None:
    (found,) = findings(tmp_path, layout)
    assert (found.level, found.message, found.hint) == ("error", message, hint)


def test_a_layout_that_is_listed_twice_is_drawn_once(tmp_path: Path) -> None:
    project = record(
        tmp_path, 'from panel import door\nwith Sheet("S", show=[door, door]): ...', DOOR
    )
    (found,) = project.findings
    assert (found.code, found.message, found.hint) == (
        "show-item",
        "door is listed twice",
        "list door once",
    )
    assert len(project.sheets[0].pictures) == 1


def test_a_list_with_a_name_gives_each_layout_the_name_of_its_class(tmp_path: Path) -> None:
    text = 'LAYOUTS = [panel, door]\nwith Sheet("S", show=LAYOUTS): ...'
    project = record(tmp_path, SHOW + text, "panel = Panel(9, 9)\ndoor = Panel(9, 9, svg=None)\n")
    assert [picture.name for picture in project.sheets[0].pictures] == ["Panel"]
    (found,) = project.findings
    assert found.message == "ferrule can't read what Panel.picture() returned: svg is missing"
    assert (found.where.line, found.frames[0].token) == (4, "LAYOUTS")


def test_a_layout_with_no_brackets_is_a_finding_and_is_drawn(tmp_path: Path) -> None:
    layout = "panel = Panel(9, 9)\n"
    (found,) = findings(tmp_path, layout, "panel")
    assert (found.message, found.hint) == ("show= takes a list", "write show=[panel]")


def test_a_part_of_a_device_is_not_asked_for_a_picture(tmp_path: Path) -> None:
    """A dot on a part looks up a pin, so `H1.lamp.picture` would be a finding of its own."""
    text = """from ferrule.hardware.generic import *
with Location("Main"): K1 = PilotLight("H1")
with Sheet("S", show=[K1.lamp]): ..."""
    (found,) = record(tmp_path, text).findings
    assert found.message == "not a strip, a cable, a device or a picture file"


def test_the_example_of_the_docs_builds(tmp_path: Path) -> None:
    (text,) = blocks(CONCEPTS, "py")
    project = record(tmp_path, text)
    assert [picture.name for picture in project.sheets[0].pictures] == ["panel", "door"]
