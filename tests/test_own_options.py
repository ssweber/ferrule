"""An option of a declaration that builds a part, on a class that returns a part of its own."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device, Faces, PartOption
from ferrule.parts import Contact, Load, Through

class Own(Contactor):
    def define(self):
        return {**super().define(), "aux": Contact(no=("83", "84"))}

class Reads(Contactor):
    def define(self):
        own = {"aux": Contact(no=("83", "84"))}
        return super().define() | ({} if self.option("aux") else own)

class Block(AuxBlock):
    def define(self):
        parts = {k: v for k, v in super().define().items() if not k.startswith("aux")}
        return {**parts, "aux[5]": Contact(no=("83", "84"))}

class Lit(Pushbutton):
    def define(self):
        return {**super().define(), "lamp": Load("X1", "X2")}

class Poles(Breaker):
    def define(self):
        return {**super().define(), "poles": Through("1", "2")}

class ThreePoles(Poles, poles=3): ...

class Narrow(Poles, poles=(1, 3)): ...

AUX = Contact(no=("83", "84"))
class Shared(Contactor):
    def define(self):
        return {**super().define(), "aux": AUX}

class Dropped(Contactor):
    def define(self):
        return {k: v for k, v in super().define().items() if not k.startswith("aux")}

# The option builds the part of each class below.
class Boxed(Breaker):
    def define(self):
        parts = super().define()
        pins = [(a.name, b.name) for a, b in parts["poles"].poles]
        return {**parts, "poles": Through(*pins, symbol="box")}

class Always(Pushbutton):
    def define(self):
        return {**super().define(), "lamp": Load("X1", "X2")}

class Between(Always):
    def define(self):
        parts = super().define()
        if not self.option("lamp"):
            del parts["lamp"]
        return parts

class Keeps(Breaker):
    drawn_as = "block"
    def define(self):
        self.ways = self.option("poles")
        return super().define()
    def sides(self):
        odd = range(1, 2 * self.ways, 2)
        return Faces(north=" ".join(map(str, odd)), south=" ".join(str(n + 1) for n in odd))

@dataclass(kw_only=True)
class Typed(Device):
    out: PartOption[str] = PartOption("PNP")
    def define(self):
        npn = self.option("out") == "NPN"
        return {"out": Contact(nc=("1", "2")) if npn else Contact(no=("1", "2"))}

class MoreTyped(Typed):
    def define(self):
        return {**super().define(), "more": Contact(no=("3", "4"))}

class Attribute(ControlRelay):
    def define(self):
        symbol = "box" if self.contacts else "contact"
        return {**super().define(), "contact": Contact(no=("13", "14"), symbol=symbol)}

with Location("Main"):
    """


FIX = "read it in define() with self.option('poles'), or fix poles on the line of class {} and remove it here"


def findings(tmp_path: Path, declaration: str) -> list[tuple[str, str, str]]:
    _, built = build_all(tmp_path, HEAD + declaration)
    return [(f.message, caret_text(f), f.hint) for f in built.findings if f.code == "option-value"]


@pytest.mark.parametrize(
    ("declaration", "message", "hint"),
    [
        (
            'Own("C1", aux="NC")',
            "aux='NC' changes nothing, because Own has the same parts with any aux=",
            "remove aux=, or read it in define() with self.option('aux')",
        ),
        (
            'Own("C1", aux=None)',
            "aux=None changes nothing, because Own has the same parts with any aux=",
            "remove aux=, or read it in define() with self.option('aux')",
        ),
        (
            'Block("B1", aux="NO")',
            "aux='NO' changes nothing, because Block has the same parts with any aux=",
            "read it in define() with self.option('aux'), or fix aux on the line of class Block "
            "and remove it here",
        ),
        (
            'Lit("PB1", lamp=False)',
            "lamp=False changes nothing, because Lit has the same parts with any lamp=",
            "remove lamp=, or read it in define() with self.option('lamp')",
        ),
        (
            # Every breaker needs poles=, so the declaration can't leave it out.
            'Poles("CB1", poles=3)',
            "poles=3 changes nothing, because Poles has the same parts with any poles=",
            FIX.format("Poles"),
        ),
        (
            'Narrow("CB1", poles=3)',
            "poles=3 changes nothing, because Narrow has the same parts with any poles=",
            FIX.format("Narrow"),
        ),
        (
            'Shared("C1", aux="NC")',
            "aux='NC' changes nothing, because Shared has the same parts with any aux=",
            "remove aux=, or read it in define() with self.option('aux')",
        ),
        (
            'Dropped("C1", aux="NC")',
            "aux='NC' changes nothing, because Dropped has the same parts with any aux=",
            "remove aux=, or read it in define() with self.option('aux')",
        ),
        (
            'ThreePoles("CB1", poles=3)',
            "poles=3 changes nothing, because ThreePoles has the same parts with any poles=",
            "remove poles=, or read it in define() with self.option('poles')",
        ),
    ],
)
def test_an_option_that_the_class_ignores_is_reported(
    tmp_path: Path, declaration: str, message: str, hint: str
) -> None:
    keyword = declaration.split(", ")[1].rstrip(")")
    assert findings(tmp_path, declaration) == [(message, keyword, hint)]


@pytest.mark.parametrize(
    "declaration",
    [
        'Own("C1")',
        'Reads("C1")',
        'Reads("C1", aux="NC")',
        'Contactor("C1", aux="NC")',
        'Keeps("CB1", poles=3)',
        'Keeps("CB1", poles=1)',
        'MoreTyped("U1", out="PNP")',
        'ControlRelay("R1", contacts="NO")',
        'Lit("PB1")',
        'Lit("PB1", lamp=True)',
        'ThreePoles("CB1")',
        'Breaker("CB1", poles=3)',
        'Boxed("CB1", poles=3)',
        'Boxed("CB1", poles=1)',
        'Between("PB1", lamp=True)',
        'Between("PB1", lamp=False)',
        'Attribute("R1", contacts="NO")',
    ],
)
def test_an_option_that_builds_its_part_is_not_reported(tmp_path: Path, declaration: str) -> None:
    assert findings(tmp_path, declaration) == []
