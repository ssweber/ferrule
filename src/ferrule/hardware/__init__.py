"""The type catalog: the generic device types that ferrule ships, and an example module of parts.

A drawing file imports each type that it uses by name. The file then shows
which parts come from the type catalog and which are the shop's own:

    from ferrule.hardware.automationdirect import C0_10DD2E_D
    from ferrule.hardware.generic import Contactor, Overload

`generic` holds the generic types, such as a breaker or a contactor. A
generic type names no maker and no part number. A part that you can buy is
a subclass of its generic type that states `part`, `maker` and `catalog`.
ferrule ships no shop's parts. `automationdirect` is an
example of a module of parts that a shop writes for itself.

The types here have no special powers. A module in this package imports
from ferrule only the names that a shop's own device types use. Each of
those names is in the `__all__` of the module that it is imported from:
`ferrule`, or a module that the docstring of `ferrule` lists, such as
`ferrule.parts`. A module may also import from another module of the type
catalog, so that a part class can subclass a generic type.
tests/test_hardware.py checks the imports of each module.

Each type was first written for a device in the Tumbler package. Terminals
are listed in the order the Tumbler PDF draws them, unless a comment names
another source. A type whose docstring names a standard, such as EN 50005,
uses that standard's labels. Tumbler's drawing lists its own labels in
stand-in classes. A label that the PDF, `examples/tumbler/tumbler.py` and its
README don't show is marked `confirmed=False`, unless a comment names its source.
Someone must check each one against a datasheet before anything is built from
it.
"""
