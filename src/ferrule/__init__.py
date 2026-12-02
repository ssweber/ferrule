"""ferrule: control panel wiring as code.

A drawing file does `from ferrule import *` and gets what `__all__` lists:
the words of the language (`as`, `~`, `.pin()` and `.unused()` need no
import), the pin functions, the declarations around the rows, and the device
types. Tooling (`record`, `RecordedProject`, `Finding`) and the primitives for
writing a device type (`Device`, `PartOption`, `Load`, `Contact`, ...) are
imported by name.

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
from ferrule.declare import Cable, Location, Project, Rail, Strip
from ferrule.device import Device as Device
from ferrule.device import Each as Each
from ferrule.device import OptionError as OptionError
from ferrule.device import PartOption as PartOption
from ferrule.device import Ref as Ref
from ferrule.devices import (
    HMI,
    Breaker,
    Click,
    Contactor,
    ControlRelay,
    Fuse,
    GasValve,
    Horn,
    IgnitionControl,
    LimitSwitch,
    Motor,
    Overload,
    PowerSupply,
    Prox3W,
    RelayModule,
    TempSwitch,
    Thermocouple,
    Transformer,
)
from ferrule.findings import Finding as Finding
from ferrule.findings import RecordError as RecordError
from ferrule.findings import UnknownName as UnknownName
from ferrule.findings import Where as Where
from ferrule.findings import finding as finding
from ferrule.findings import site as site
from ferrule.grammar import And, Or, Sheet, comment, load, power, sense, wire
from ferrule.lock import new_numbers as new_numbers
from ferrule.lock import write_lock as write_lock
from ferrule.parts import Attach as Attach
from ferrule.parts import Contact as Contact
from ferrule.parts import Earth, Return, Shield, Supply
from ferrule.parts import Input as Input
from ferrule.parts import Joins as Joins
from ferrule.parts import Jumper as Jumper
from ferrule.parts import Load as Load
from ferrule.parts import Pin as Pin
from ferrule.parts import Port as Port
from ferrule.parts import Source as Source
from ferrule.parts import Through as Through
from ferrule.parts import Transform as Transform
from ferrule.project import RecordedProject as RecordedProject
from ferrule.record import record as record
from ferrule.view import DeviceView as DeviceView

__version__ = version("ferrule")

__all__ = [
    # the language
    "Sheet",
    "power",
    "wire",
    "load",
    "sense",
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
    "Cable",
    # device types
    "Breaker",
    "Click",
    "Contactor",
    "ControlRelay",
    "Fuse",
    "GasValve",
    "HMI",
    "Horn",
    "IgnitionControl",
    "LimitSwitch",
    "Motor",
    "Overload",
    "PowerSupply",
    "Prox3W",
    "RelayModule",
    "TempSwitch",
    "Thermocouple",
    "Transformer",
]
