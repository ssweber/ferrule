"""Draw one ladder sheet of a built project as a scene.

`ladder_sheet(built, number)` draws page *number* of the package that
`ferrule.grid.page` draws from the grid of each sheet: the border and
title band, the rows and the figures of the page. It keeps the package of
the last project and style that it drew, so the pages of one project come
from one package. `ferrule.grid.draw` lists the groups of the rows, and
`ferrule.figures.draw` lists the groups of a figure.
"""

from __future__ import annotations

import weakref

from ferrule.built import BuiltProject
from ferrule.grid import page
from ferrule.scene import Scene
from ferrule.style import STYLE, Style


def ladder_sheet(built: BuiltProject, number: int, style: Style = STYLE, extra: int = 0) -> Scene:
    """Return the scene of sheet *number* of *built*: its border, its rows, its figures and its note.

    *extra* picks an extra page that the sheet's rows go on to: 1 for
    sheet 4.1 (decisions #156). The scene is the page of
    `ferrule.grid.page` that prints that number. Raise KeyError when
    *built* has no such page.
    """
    label = f"{number}.{extra}" if extra else str(number)
    return page.draw(built, _package(built, style).page(label))


_last: list[tuple[weakref.ref[BuiltProject], Style, page.Package]] = []
"""The package that `ladder_sheet()` drew last, with its project and style."""


def _package(built: BuiltProject, style: Style) -> page.Package:
    """Return the package of *built* in *style*, drawn once for the last pair asked for."""
    for project, kept, found in _last:
        if project() is built and kept == style:
            return found
    found = page.package(built, style)
    _last[:] = [(weakref.ref(built), style, found)]
    return found
