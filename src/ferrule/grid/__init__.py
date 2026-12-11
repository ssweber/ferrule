"""Each ladder sheet as a grid of cells, composed from the built project.

`compose` returns the grid of a sheet. `cut` cuts that grid into the
pages that fit. `nets` reads what the pages connect and compares it with
the wires of the build. `text` writes the grid for a
person to read. `layers` lists the labels, the pin names, the wire numbers
and the stubs of a grid, each on a named anchor. `place` gives each
column, each track and each of those entries a place, on a level page or an
upright one. `draw` turns the result into a scene, and `sheet` runs all of
them for one sheet. `refs` lists the cross-references of a page, and
`page` draws every sheet of a project as whole pages: the rows, the
border, the figures and the references.

The layout in `ferrule.layout` does not use this package. `ferrule.ladder`
draws a sheet from it only when `Style.placer` is "grid", and no preset
and no output sets that.
"""
