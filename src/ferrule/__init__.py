"""ferrule: control panel wiring as code.

Status: design complete, implementation not started. See docs/design.md.
The public vocabulary will be: Sheet, power, wire, load, sense (+ `as`),
the generic pin calls .to() .ground() .shield() .across(), and pyrung's
~ / Or / And for contacts.
"""

from importlib.metadata import version

__version__ = version("ferrule")
