"""The hint of a finding: words, and code that you can paste into the drawing file.

    Hint("connect it with ", Code(pump, ".pin(Earth, ", earth, ")"))

A `Code` holds the devices and rails that it names, and not their names. The
tag of a device is what the drawing prints, and the drawing file can bind the
device to any name: `pump = Motor("MTR1")`. So the names are read from the
file once it has run (`Names`), and the hint then reads "connect it with
pump.pin(Earth, PE)". `carets.place()` fills in the text of each hint.

A hint that replaces the words under the caret repeats the file's own words, as
text in a `Code`. They are right also for `relays[0]` or the variable of a loop.

Any other thing with no name of its own in the file has the name that its tag
suggests. If the file uses that name for something else, the code has another
name, such as `MTR1_2`, because a pasted line must never wire another device.

A hint with no code is plain text. Code in an example that names no thing of
the drawing, such as `C1("17")`, is plain text too.
"""

from __future__ import annotations

import keyword
import re
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field
from itertools import chain, count


def py_name(tag: str) -> str:
    """Return the Python name that a drawing file most likely binds *tag* to (`R5-8` is `R5_8`)."""
    return re.sub(r"\W", "_", tag)


def is_name(text: str) -> bool:
    """Say whether a drawing file can bind *text* as a name."""
    return text.isidentifier() and not keyword.iskeyword(text)


@dataclass(frozen=True, eq=False)
class Unrecorded:
    """A device or a strip with no record, because a finding leaves it out.

    Two of them are equal only when they hold one object. A device itself has
    no hash.
    """

    what: object

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Unrecorded) and self.what is other.what

    def __hash__(self) -> int:
        return id(self.what)


@dataclass(frozen=True)
class Names:
    """The names of a drawing file that the code in a hint can use.

    `bound` maps each thing of the drawing to a name that means this thing
    wherever the file has it. A device, a strip or a cable is its record there,
    or an `Unrecorded` when it has none. A part is the pair of the record and
    the part's name, with the call that writes its wire numbers and its color
    after them when the file binds the part with such a call. `taken` holds
    every name that the file uses, so the code can't bind one to a thing of
    its own.
    """

    bound: Mapping[object, str] = field(default_factory=dict)
    taken: Set[str] = frozenset()

    def free(self, tag: str) -> str:
        """Return the Python name of *tag* when nothing in the file has it, else one like `MTR1_2`.

        It never counts up to `MTR2`, because that can be the tag of another device.
        """
        base = _python_name(tag)
        return self._first(base, (f"{base}_{n}" for n in count(2)))

    def new(self, name: str) -> str:
        """Return *name* when nothing in the file has it, else the next one: `PE2` after `PE`."""
        base = _python_name(name)
        stem = base.rstrip("0123456789")
        return self._first(base, (f"{stem}{n}" for n in count(int(base[len(stem) :] or 1) + 1)))

    def _first(self, base: str, others: Iterator[str]) -> str:
        return next(name for name in chain([base], others) if name not in self.taken)


def _python_name(text: str) -> str:
    """Return *text* as a name that Python accepts: `R5_8`, `_1AH`, or `if_`."""
    name = py_name(text)
    if not name.isidentifier():
        name = f"_{name}"
    return f"{name}_" if keyword.iskeyword(name) else name


@dataclass(frozen=True)
class Named:
    """A thing of the drawing in a `Code`, written as the name that the file binds to it.

    `what` is the thing, as `Names.bound` has it. `otherwise` is what the
    code writes when the file binds it to no name. That is the tag of a
    device, or the code of a part from the name of its device, such as
    `C1.aux`. `after` is what the code writes after the name of the thing,
    such as the `.coil` of `R5.coil`. It is not written after `otherwise`.
    """

    what: object
    otherwise: str | Code
    after: str = ""


@dataclass(frozen=True)
class New:
    """A name that the pasted code binds itself, such as the PE of `PE = Rail.earth("PE")`.

    `quoted` writes it as text, for the tag of the thing that the code declares.
    """

    name: str
    quoted: bool = False


@dataclass(frozen=True, init=False)
class Code:
    """Python code in a hint. Its parts are text, and the things that the text names.

    `str()` writes each thing by its tag, as the message of a finding names it.
    """

    parts: tuple[str | Named | New, ...]

    def __init__(self, *parts: str | Named | New | Code) -> None:
        flat: list[str | Named | New] = []
        for part in parts:
            flat += part.parts if isinstance(part, Code) else (part,)
        object.__setattr__(self, "parts", tuple(flat))

    def __str__(self) -> str:
        return self.text()

    def text(self, names: Names | None = None) -> str:
        """Return the code with the names in *names*, or with the tags when *names* is None."""
        out = []
        for part in self.parts:
            match part:
                case str():
                    out.append(part)
                case New(name, quoted):
                    name = name if names is None else names.new(name)
                    out.append(f'"{name}"' if quoted else name)
                case Named(what, otherwise, after):
                    if names is not None and what in names.bound:
                        out.append(names.bound[what] + after)
                    elif isinstance(otherwise, Code):
                        out.append(otherwise.text(names))
                    else:
                        out.append(py_name(otherwise) if names is None else names.free(otherwise))
        return "".join(out)


@dataclass(frozen=True, init=False)
class Hint:
    """What to do about a finding: words, and the code to write."""

    parts: tuple[str | Code, ...]

    def __init__(self, *parts: str | Code | Hint) -> None:
        flat: list[str | Code] = []
        for part in parts:
            flat += part.parts if isinstance(part, Hint) else (part,)
        object.__setattr__(self, "parts", tuple(part for part in flat if part != ""))

    def __str__(self) -> str:
        return self.text()

    def text(self, names: Names | None = None) -> str:
        """Return the hint with the names in *names*, or with the tags when *names* is None."""
        return "".join(p if isinstance(p, str) else p.text(names) for p in self.parts)


Words = str | Code | Hint
"""What a finding accepts as its hint, or as a part of one."""


def spread(words: Sequence[Words], between: str = ", ", last: str | None = None) -> Hint:
    """Return *words* with *between* after each one, and *last* in place of it before the last one.

    `spread(names, last=" or ")` is "A, B or C".
    """

    def each() -> Iterator[Words]:
        for i, word in enumerate(words):
            if i:
                yield last if last is not None and i == len(words) - 1 else between
            yield word

    return Hint(*each())


def code_list(codes: Sequence[str | Code]) -> Code:
    """Return *codes* as the items of one call or tuple: `TB[1], CBL3.BN`."""
    parts: list[str | Code] = []
    for code in codes:
        parts += [", ", code] if parts else [code]
    return Code(*parts)
