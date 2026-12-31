"""Read the drawing that an object of a `show=` returns, such as a panel or a door of dinrail.

dinrail (https://pyrung.com/dinrail/) lays out a panel. ferrule never imports
it, and each of the two tools works without the other. ferrule knows only that
the object has a method `picture()`. The method returns an object with these
fields:

- `width` and `height`: the full size of the drawing, from 1 to 100000 mm.
- `svg`: the elements of the drawing, for inside an `<svg>` element. Each shape
  states its own fill, stroke and font, because the styles of ferrule's page
  apply to it too.
- `pdf`: the same drawing as the operators of a PDF page, in ASCII. They set
  the line and text styles that they rely on.
- `pdf_resources`: the PDF dictionary that `pdf` needs, in ASCII.
- `findings`: what the other tool reports about the drawing. Each finding has
  a `level`, a `text`, and a `where` such as "C:/panels/panel.py:12".
- `text`: the size of the largest text in mm, at the full size of the drawing.
  A tool that can draw larger text has this field, and `picture(text=6)` asks
  it for text of up to 6 mm. It draws what fits. An older dinrail lacks the field.

`svg` and `pdf` count in mm from the top left corner, with y down.

`read_layout()` calls the method once and returns a `Layout` with the findings,
or a `Refused` that says what is wrong. Code past this module trusts the layout.
Only the page knows how small a drawing prints, so it asks for larger text with
`Layout.with_text()`.
ferrule neither parses nor changes the SVG and PDF texts. So a mistake in their
code reaches the page.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar, Literal, Protocol, TypeGuard, cast

from ferrule.findings import Finding, Level, Where, finding
from ferrule.pictures import Refused
from ferrule.quantities import Wrong, number, shown

# What the code of another tool can raise. A `sys.exit()` in it must not end the build.
_RAISED = (Exception, SystemExit)

_LEVELS: dict[str, Level] = {"error": "error", "warning": "warning", "info": "info"}


class HasPicture(Protocol):
    """An object that returns a drawing of itself, such as a panel of dinrail."""

    def picture(self) -> object: ...


class _HasSizes(Protocol):
    """An object whose drawing comes with larger text on request."""

    def picture(self, *, text: float) -> object: ...


@dataclass(frozen=True)
class Layout:
    """A drawing with a real size, from another tool.

    `name` is what the `show=` writes for it, such as "panel", or the name of
    its class when the `show=` writes no name for it. `width` and `height` are
    its full size in mm. `text` is the size of its largest text at full size, in
    mm, or None when the tool draws its text in one size only.
    """

    kind: ClassVar[Literal["layout"]] = "layout"

    name: str
    width: float
    height: float
    svg: str = field(repr=False)
    pdf: str = field(repr=False)
    pdf_resources: str = field(repr=False)
    text: float | None = None
    source: HasPicture | None = field(default=None, repr=False, compare=False)

    @property
    def largest(self) -> tuple[float, float]:
        """The full size in points, which is the largest width and height that the layout prints at."""
        return self.width * 72 / 25.4, self.height * 72 / 25.4

    def with_text(self, size: float) -> Layout:
        """Return the drawing with text of up to *size* mm, as large as the other tool has room for.

        The findings are the ones that the build already has, so they are not read again.
        """
        if self.source is None or self.text is None or size <= self.text:
            return self
        source = cast(_HasSizes, self.source)
        try:
            larger, _ = _read(source.picture(text=size), self.name)
        except (_BadField, *_RAISED):  # the drawing that the build already has is a good one
            return self
        return replace(larger, source=self.source)

    def as_dict(self) -> dict[str, str | float]:
        """Return the name, the kind and the full size in mm, without the texts of the drawing."""
        return {
            "name": self.name,
            "kind": self.kind,
            "width": self.width,
            "height": self.height,
        }


def is_from(item: object, package: str) -> bool:
    """Say whether the class of *item*, or a class that it extends, is defined in *package*."""
    return any(
        str(getattr(cls, "__module__", "")).partition(".")[0] == package
        for cls in type(item).__mro__
    )


def has_picture(item: object) -> TypeGuard[HasPicture]:
    """Say whether *item* is no object of ferrule and has a method `picture()`.

    ferrule's own objects are left out, because `K1.picture` would look up a
    pin named "picture" and report that there is none.
    """
    if is_from(item, "ferrule"):
        return False
    try:
        return callable(getattr(item, "picture", None))
    except _RAISED:
        return False


def read_layout(item: HasPicture, name: str) -> tuple[Layout, list[Finding]] | Refused:
    """Return the drawing of *item*, which the messages call *name*, and the findings about it."""
    try:
        layout, found = _read(item.picture(), name)
        return replace(layout, source=item), found
    except _BadField as err:
        fix = "correct picture(). `python -m pydoc ferrule.layouts` lists what it has to return"
        if is_from(item, "dinrail"):
            fix = "update ferrule and dinrail"
        return Refused(f"ferrule can't read what {name}.picture() returned: {err}", fix)
    except _RAISED as err:
        problem = type(err).__name__
        try:
            problem = " ".join(f"{problem}: {err}".split()).removesuffix(":")
        except _RAISED:  # an error whose own text raises
            pass
        return Refused(
            f"{name}.picture() raised {problem}",
            f"call {name}.picture() in the file of the layout to see the whole error",
        )


class _BadField(Exception):
    """Raised for a field that ferrule can't use. The text names the field and says why."""


def _read(given: object, name: str) -> tuple[Layout, list[Finding]]:
    """Return the drawing and the findings of *given*, or raise `_BadField`."""
    width, height = _size(given, "width"), _size(given, "height")
    svg = _text(given, "svg", "UTF-8")
    pdf, resources = _text(given, "pdf", "ASCII"), _text(given, "pdf_resources", "ASCII")
    reported = _get(given, "findings")
    if not isinstance(reported, tuple | list):
        raise _BadField("findings is not a list or a tuple")
    findings = [_finding(each, f"findings[{n}].") for n, each in enumerate(reported)]
    text = None if getattr(given, "text", None) is None else number("text", _get(given, "text"))
    if isinstance(text, Wrong):
        raise _BadField(text.message)
    return Layout(name, width, height, svg, pdf, resources, text), findings


def _get(given: object, field: str, of: str = "") -> object:
    """Return *field* of *given*. *of* stands before its name in a message."""
    try:
        return getattr(given, field)
    except AttributeError:
        raise _BadField(f"{of}{field} is missing") from None


def _size(given: object, field: str) -> float:
    size = number(field, _get(given, field))
    if isinstance(size, Wrong):
        raise _BadField(size.message)
    # Far outside this range, the numbers of a page round to 0 or overflow.
    if not 1 <= size <= 100_000:
        raise _BadField(f"{field}={size:g} is not from 1 to 100000 mm")
    return size


def _text(given: object, field: str, encoding: str, of: str = "") -> str:
    text = _get(given, field, of)
    if not isinstance(text, str):
        raise _BadField(f"{of}{field} is not text")
    try:
        text.encode(encoding)
    except UnicodeEncodeError as err:
        wrong = ascii(text[err.start])
        raise _BadField(f"{of}{field} has {wrong}, which {encoding} can't hold") from None
    return text


def _finding(given: object, of: str) -> Finding:
    """Return *given*, a finding of the other tool, as a finding of ferrule, or raise `_BadField`."""
    text, where = _text(given, "text", "UTF-8", of), _text(given, "where", "UTF-8", of)
    # A path on Windows has a colon of its own.
    file, _, line = where.rpartition(":")
    if not file or not line.isdecimal():
        raise _BadField(f'{of}where={shown(where)} is not a place such as "panel.py:12"')
    stated = _text(given, "level", "UTF-8", of)
    level = _LEVELS.get(stated)
    if level is None:
        raise _BadField(f"{of}level={shown(stated)} is not error, warning or info")
    return finding("layout", Where(file, int(line)), hint="", problem=text, level=level)
