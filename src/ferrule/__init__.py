"""ferrule: control panel wiring as code.

A drawing file does `from ferrule import *` and gets what `__all__` lists:
the words of the language (`as`, `~`, `.pin()` and `.unused()` need no
import), the pin functions, the declarations around the rows, and the
primitives for writing a device type. No device type comes with it. The
types that ferrule ships are in the type catalog, `ferrule.hardware`, and a
drawing file imports each one that it uses by name:

    from ferrule import *
    from ferrule.hardware.generic import Contactor, Overload

Tooling (`record`, `build`, `RecordedProject`, `BuiltProject`) is imported by
name.

`ferrule.record(path)` runs a drawing file and returns what it declared and
what each block said. `ferrule.build(project)` resolves that record into the
built project: circuit points, devices, wire numbers, the wire list and the
findings. `ferrule.new_numbers(built)` lists the numbers that the build
derived, and `ferrule.write_lock(built)` adds them to `ferrule.lock`. See
docs/design.md.
"""

from importlib.metadata import version

from ferrule.build import build as build
from ferrule.built import BuiltProject as BuiltProject
from ferrule.declare import Bank, Cable, Comb, Location, Project, Rail, Strip, Terminals
from ferrule.device import REQUIRED as REQUIRED
from ferrule.device import Device as Device
from ferrule.device import Each as Each
from ferrule.device import OptionError as OptionError
from ferrule.device import PartOption as PartOption
from ferrule.device import Ref as Ref
from ferrule.findings import Finding as Finding
from ferrule.findings import RecordError as RecordError
from ferrule.findings import UnknownName as UnknownName
from ferrule.findings import Where as Where
from ferrule.findings import finding as finding
from ferrule.findings import site as site
from ferrule.grammar import And, Or, Sheet, comment, feed, load, power, sense, wire
from ferrule.lock import new_chains as new_chains
from ferrule.lock import new_numbers as new_numbers
from ferrule.lock import new_terminals as new_terminals
from ferrule.lock import write_lock as write_lock
from ferrule.parts import Attach as Attach
from ferrule.parts import Bus as Bus
from ferrule.parts import Connector as Connector
from ferrule.parts import Contact as Contact
from ferrule.parts import Decl as Decl
from ferrule.parts import Earth, Return, Shield, Supply
from ferrule.parts import Faces as Faces
from ferrule.parts import Group as Group
from ferrule.parts import Host as Host
from ferrule.parts import Input as Input
from ferrule.parts import Joins as Joins
from ferrule.parts import Jumper as Jumper
from ferrule.parts import Load as Load
from ferrule.parts import Pin as Pin
from ferrule.parts import Port as Port
from ferrule.parts import Reference as Reference
from ferrule.parts import Source as Source
from ferrule.parts import Through as Through
from ferrule.parts import Transform as Transform
from ferrule.project import RecordedProject as RecordedProject
from ferrule.quantities import HP, VA, Amps, Watts, tolerance_of
from ferrule.record import record as record
from ferrule.rules import check_interlock as check_interlock
from ferrule.view import DeviceView as DeviceView
from ferrule.view import PartView as PartView

__version__ = version("ferrule")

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
    # primitives for writing a device type
    "Device",
    "PartOption",
    "REQUIRED",
    "Each",
    "Decl",
    "Pin",
    "Load",
    "Through",
    "Contact",
    "Source",
    "Input",
    "Transform",
    "Port",
    "Reference",
    "Attach",
    "Connector",
    "Joins",
    "Jumper",
    "Group",
    "Faces",
    "Bus",
    "Host",
    # what a part draws or carries: draw=VA(sealed=7, inrush=70), rating=HP(5, volts="480vac")
    "Watts",
    "VA",
    "Amps",
    "HP",
    # a tolerance from the data files: Load(..., tolerance=tolerance_of("motor"))
    "tolerance_of",
    # what a device type's check(view) method reads and returns
    "DeviceView",
    "PartView",
    "Finding",
    "finding",
    "site",
    # rules that a check(view) method can call
    "check_interlock",
]
