"""ferrule: control panel wiring as code.

A drawing file does `from ferrule import *` and gets what `__all__` lists:
the words of the language (`as`, `.no`, `.nc`, `.pin()` and `.spare()`
need no import), the pin functions, the declarations around the rows, and
`tolerance_of` for a declaration's `tolerance=`. No device type comes with
it. The types that ferrule ships are in the type catalog, `ferrule.hardware`,
and a drawing file imports each one that it uses by name:

    from ferrule import *
    from ferrule.hardware.generic import Contactor, Overload

A file that writes its own device type imports the primitives by name from
the module that defines them. Each of these modules lists them in its
`__all__`:

    from ferrule.device import Device
    from ferrule.parts import Load

- `ferrule.device`: `Device`, the base of every type, and its options.
- `ferrule.parts`: the parts and pins of a type, such as `Load` and `Contact`.
- `ferrule.positions`: the contacts of a selector switch, from its positions.
- `ferrule.relays`: the option that names the relays of a module.
- `ferrule.quantities`: the ratings and draws, such as `VA(12)`.
- `ferrule.view`, `ferrule.findings` and `ferrule.rules`: what a type's
  `check(view)` method reads, returns and calls.

Tooling (`record`, `build`, `RecordedProject`, `BuiltProject`) is imported by
name. So is `Panel`, with which a test moves devices and looks at what has power.

`ferrule.record(path)` runs a drawing file and returns what it declared and
what each block said. `ferrule.build(project)` resolves that record into the
built project: circuit points, devices, wire numbers, the wire list and the
findings. `ferrule.new_numbers(built)` lists the numbers that the build
derived, each with the ends of its wire, and `ferrule.write_lock(built)`
writes them to `ferrule.lock`, as the command `ferrule lock` does. It does not
change `built`, so build again before you draw pages without DRAFT.
"""

from importlib.metadata import version

from ferrule.build import build as build
from ferrule.built import BuiltProject as BuiltProject
from ferrule.declare import Cable, Location, Project, Rail
from ferrule.grammar import And, Or, Sheet, comment, feed, load, power, sense, wire
from ferrule.lock import LockChanged as LockChanged
from ferrule.lock import new_chains as new_chains
from ferrule.lock import new_numbers as new_numbers
from ferrule.lock import new_terminals as new_terminals
from ferrule.lock import write_lock as write_lock
from ferrule.panel import Panel as Panel
from ferrule.parts import Earth, Return, Shield, Supply
from ferrule.project import RecordedProject as RecordedProject
from ferrule.quantities import tolerance_of
from ferrule.record import record as record
from ferrule.strips import Bank, Comb, Strip, Terminals

__version__ = version("ferrule")

# Each name here is one that a drawing file writes outside a class. tests/test_star.py fails
# when no example, docs page or test drawing writes it.
__all__ = [
    # the language
    "Sheet",
    "power",
    "wire",
    "load",
    "sense",
    "feed",
    "comment",
    "Or",
    "And",
    # pin functions, for .pin(function, point)
    "Return",
    "Supply",
    "Earth",
    "Shield",
    # declarations around the rows
    "Project",
    "Location",
    "Rail",
    "Strip",
    "Bank",
    "Terminals",
    "Comb",
    "Cable",
    # a row of a tolerances table, for the tolerance= of a declaration
    "tolerance_of",
]
