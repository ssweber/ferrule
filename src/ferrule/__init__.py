"""ferrule: control panel wiring as code.

Status: design in progress, implementation not started. See docs/design.md.
The public vocabulary will be: Sheet, power, wire, load, sense (+ `as`),
the generic pin calls .to() .ground() .shield() .across() .unused(), and
from pyrung ~ / Or / And / comment.
"""

from importlib.metadata import version

__version__ = version("ferrule")
