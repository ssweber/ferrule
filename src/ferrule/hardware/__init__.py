"""The type catalog: the device types that ferrule ships, organized by maker.

A drawing file imports each type that it uses by name. The file then shows
which parts come from the type catalog and which are the shop's own:

    from ferrule.hardware.automationdirect import Click
    from ferrule.hardware.generic import Contactor, Overload

A type for one maker's parts lives in a module named for that maker. A type
that many makers build, such as a breaker or a contactor, lives in `generic`.

The types here have no special powers. A module in this package imports from
`ferrule` only names that `ferrule.__all__` lists, the same names that a
shop's own device types use. A module may also import from another module of
the type catalog, so that a maker's type can subclass a generic one.
tests/test_hardware.py checks the imports of each module.

Each type was first written for a device in the Tumbler package. Terminals
are listed in the order the Tumbler PDF draws them, unless a comment names
another source. A label that the PDF, `examples/tumbler/tumbler.py`, its
README and the design documents don't show is marked `confirmed=False`.
Someone must check each one against a datasheet before anything is built from
it.
"""
