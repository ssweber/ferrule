"""The names of terminals and cores, which a strip and a cable read in the same way.

A row writes such a name after a dot or in brackets.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from keyword import iskeyword
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    NoReturn,
    Self,
    TypeGuard,
    overload,
)

from ferrule.carets import line_of
from ferrule.context import where
from ferrule.device import (
    Ref,
    Several,
    class_key,
    has_property,
    run_of,
    spoiled,
    stands_in,
)
from ferrule.findings import StandIn, UnknownName, Where
from ferrule.hints import Code, Hint, Named, Words, py_name
from ferrule.project import (
    DeviceRec,
    RecordedProject,
    dotted,
    lines_code,
    misused_point,
    part_name,
)
from ferrule.quantities import shown
from ferrule.truth import NoTruth

if TYPE_CHECKING:
    from ferrule.declare import Cable
    from ferrule.strips import Strip


@dataclass(frozen=True)
class PartLine:
    """The part number that a part class of a strip or a cable states, and where.

    `part_class` is the key of the class that states it (`device.class_key`).
    `part_at` is the `part = "..."` line, or None when it can't be found.
    The check `part-twice` reads it.
    """

    part: str
    part_class: str
    part_at: Where | None


def _note_part(cls: type[Strip | Cable]) -> None:
    """Set `_part_line` of *cls* when its body states `part`. A subclass that keeps it inherits it.

    The class's module is loaded while its body runs, so its file can be read here.
    """
    if "part" in vars(cls):
        part = vars(cls)["part"]
        cls._part_line = (
            None if part is None else PartLine(part, class_key(cls), line_of(cls, "part"))
        )


class TerminalRef(Ref):
    """One terminal or bank, as a row names it: `TB4[9]`, `TB4.GND` or `TB2.P`."""

    __slots__ = ()
    kind: ClassVar[str] = "terminal"

    @property
    def plain_code(self) -> Code:
        assert isinstance(self.device, Places) and self.part is not None
        return self.device._part_code(self.part)

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Ref:
        details = {"color": color, "gauge": gauge, "kind": kind}
        misused_point(self.text, self.kind, labels, self.code, **details)
        return self

    def __invert__(self) -> Ref:
        misused_point(self.text, self.kind, "~", self.code)
        return self

    @property
    def nc(self) -> Ref:
        """Report `.nc`, because a terminal, a bank or a core is no contact."""
        misused_point(self.text, self.kind, ".nc", self.code)
        return self

    @property
    def no(self) -> Ref:
        """Report `.no`, because a terminal, a bank or a core is no contact."""
        misused_point(self.text, self.kind, ".no", self.code)
        return self

    @stands_in
    def __getitem__(self, index: object) -> StandIn:
        """Report `unknown-part`, because a terminal, a bank or a core has no index: `TB4.P[3]`."""
        places = self.device
        assert isinstance(places, Places), places
        hint = places._index_hint(self, index)
        raise UnknownName("unknown-part", where(), f"{self.text} takes no index", hint)


class GroupTerminalRef(TerminalRef):
    """The terminal of a group that holds one, as a row names it by its group: `TB5.V24`.

    `part` is the terminal, so the row lands where `TB5[1]` does. `name` is
    the name of the group.
    """

    __slots__ = ("name",)

    def __init__(self, strip: Places, part: str, name: str) -> None:
        super().__init__(strip, part)
        self.name = name

    @property
    def text(self) -> str:
        return part_name(self.device._rec.tag, self.name)

    @property
    def plain_code(self) -> Code:
        rec = self.device._rec
        return Code(Named((rec, self.part), Code(rec.code, f".{self.name}")))


class StartRef(TerminalRef):
    """A bank, and the terminal where its count starts, as a row names it: `TB1["6.."]`.

    `part` is the bank. `start` is the marking of the terminal, as text.
    `spot_text` is what the row writes after the strip, such as `["6.."]`.
    """

    __slots__ = ("spot_text", "start")

    def __init__(self, strip: Places, bank: str, start: str, written: str) -> None:
        super().__init__(strip, bank)
        self.start = start
        self.spot_text = _bracket(written)

    @property
    def text(self) -> str:
        return py_name(self.device._rec.tag) + self.spot_text

    @property
    def plain_code(self) -> Code:
        rec = self.device._rec
        return Code(Named((rec, self.part, self.spot_text), Code(rec.code, self.spot_text)))


NOTE_HINT = "remove note=. It says what to do with a spare conductor: a core of a Cable, or a lead of a cordset or a pigtail"
"""The hint for a `note=` on something that is no conductor (`spare-note`)."""


class Places(NoTruth):
    """The names of terminals or cores, which a strip and a cable read in the same way.

    `_keys` holds the part of each number, marking and bank. A row writes a
    part such as "[7]" in brackets, and one such as "BN" after a dot.
    """

    tag: str
    where: Where
    _rec: DeviceRec
    _keys: dict[int | str, str]
    # What a finding about a marking calls the strip, when that is not its tag.
    _named: str = ""
    _ref: ClassVar[type[TerminalRef]] = TerminalRef

    # Without this, Python would iterate a strip through `__getitem__`, which has no end.
    __iter__ = None

    def __getattr__(self, name: str) -> Ref:
        if has_property(self, name):
            return object.__getattribute__(self, name)
        if name.startswith("_") or ("_rec" not in self.__dict__ and not spoiled(self)):
            raise AttributeError(name)
        return self._dotted(name)

    @stands_in
    def _dotted(self, name: str) -> Ref:
        ref = self._find(name)
        if ref is None:
            self._wrong_name(name)
        return ref

    @overload
    def __getitem__(self, number: int) -> Ref: ...
    @overload
    def __getitem__(self, number: str) -> Ref | tuple[Ref, ...]: ...
    @overload
    def __getitem__(self, number: tuple[int, ...]) -> tuple[Ref, ...]: ...
    @stands_in
    def __getitem__(self, number: Any) -> Any:
        if isinstance(number, tuple) and all(type(n) is int for n in number):
            refs = [self._find(self._key_of(n)) for n in number]
            if all(ref is not None for ref in refs):
                return Several(refs)
        elif type(number) in (int, str):
            key = self._key_of(number)
            ref = self._find(key)
            if ref is not None and (key.startswith("[") or self._names_place(number)):
                return ref
            if ref is None and isinstance(number, str) and ".." in number:
                if (run := run_of(number)) and not run[0]:
                    return self._span(number, run[1], run[2])
                if (named := self._from_dots(number)) is not None:
                    return named
        self._wrong(number)

    def _from_dots(self, text: str) -> Ref | tuple[Ref, ...] | None:
        """Return what *text*, which has two dots and is no run of numbers, names, or None."""
        return None

    def _span(self, text: str, low: int, high: int, level: str = "") -> tuple[Ref, ...]:
        """Return the places of the run *text*, such as "1..3", from *low* to *high*.

        `X1["1..3"]` is short for `X1[1, 2, 3]`. *level* is what follows each
        number on a strip with levels, such as the ".3" of `X1["6.3..8.3"]`.
        """
        if low > high:
            turned = Code(self._rec.code, f'["{high}{level}..{low}{level}"]')
            hint = Hint("write the low end first: ", turned)
            raise UnknownName("unknown-part", where(), f'"{text}" counts down', hint)
        marks = [f"{n}{level}" if level else n for n in range(low, high + 1)]
        refs = {mark: self._find(self._key_of(mark)) for mark in marks}
        if any(ref is None for ref in refs.values()):
            # The run says what the tuple of its numbers says, such as which levels to write.
            self._wrong(tuple(refs))
        return Several(ref for ref in refs.values() if ref is not None)

    def _key_of(self, marking: int | str) -> str:
        """Return the part of the place marked *marking*, or an empty string when there is none."""
        return self._keys.get(marking, "")

    def _names_place(self, number: object) -> bool:
        """Say whether *number* names a place by where it is, apart from its marking."""
        return False

    def _index_hint(self, ref: TerminalRef, index: object) -> Hint:
        """Return the hint for *ref* with an index after it, such as `TB4.P[3]`."""
        return Hint("write ", ref.code)

    def _spot(self, key: str) -> str:
        """Return what a row writes after the name to name the part *key*, such as `[7]` or `.BN`."""
        return dotted(key)

    def _written(self, key: str) -> str:
        """Return how a row writes the part *key*, such as `TB[7]` or `TB.BN`."""
        return py_name(self.tag) + self._spot(key)

    def _part_code(self, key: str) -> Code:
        """Return the part *key* in the code of a hint."""
        return self._rec.part_code(key)

    def _lines_code(self, keys: Sequence[str]) -> Code:
        """Return the parts *keys* in the code of a hint, one for each line of a row."""
        places = [(self._rec, self._spot(key), self._part_code(key)) for key in keys]
        return lines_code(places, ())

    def _find(self, key: str) -> Ref | None:
        """Return the place that a row names as *key*, such as "[7]" or "BN", or None."""
        return self._ref(self, key) if key in self._rec.parts else None

    def _found(self) -> dict[str, str]:
        """Return the part of each name and marking, as text, for the hint after a mistake."""
        parts = self._rec.parts
        found = {key: key for key in parts}
        return found | {str(marking): key for marking, key in self._keys.items() if key in parts}

    def _mark(self, marking: object, wrong: Callable[[str, str], None], twice: str) -> str | None:
        """Return the part of a place marked *marking*, or None after reporting a mistake in it.

        *twice* is the hint when another place has the marking.
        """
        if not _is_marking(marking, wrong):
            return None
        return self._add(marking, self._key(marking), wrong, twice)

    def _colon_mark(self, project: RecordedProject, mark: str, at: Where | None) -> None:
        """Add a `name-colon` warning when the marking *mark* of a terminal or a core has a colon.

        *at* is where a class writes the marking, or None when the declaration
        does. Two strips of the class give one warning, so it names no tag.
        """
        fixed = mark.replace(":", "")
        first, _, last = mark.rpartition(":")
        tag = self.tag if at is None else "<tag>"
        printed = f"{tag}:{mark}"
        kind = self._ref.kind
        project.report_colon(
            mark,
            at or self.where,
            json.dumps(mark, ensure_ascii=False),
            json.dumps(fixed, ensure_ascii=False),
            label=f"the lock and the wire list print this {kind} as {printed}",
            hint=f'mark the {kind} without a colon, such as "{fixed}". {printed} reads like '
            f"the pin {last} of {tag}:{first}",
        )

    def _key(self, marking: int | str) -> str:
        """Return how a row names a place marked *marking*: "GND" after a dot, "[7]" in brackets."""
        name = dot_name(self, marking) if isinstance(marking, str) else None
        return name or _bracket(marking)

    def _add(
        self, marking: int | str, key: str, wrong: Callable[[str, str], None], twice: str
    ) -> str | None:
        """Return *key*, the part of *marking*, or None after reporting that it is taken."""
        taken = {part: other for other, part in self._keys.items()}
        if str(marking) in map(str, self._keys):
            wrong(f"two {self._ref.kind}s are marked {marking}", twice)
        elif key in taken:
            both = part_name(self._named or self.tag, key)
            wrong(f"{taken[key]} and {marking} would both be {both}", "change one marking")
        else:
            self._keys[marking] = key
            return key
        return None

    def _wrong_name(self, name: str) -> NoReturn:
        """Raise the error for *name*, which a row wrote after a dot."""
        self._unknown(f".{name}", where())

    def _wrong(self, item: object) -> NoReturn:
        """Raise the error for *item*, which a row wrote in brackets."""
        listed: list[object] = [item]
        if isinstance(item, list | tuple | range | slice):
            listed = [] if isinstance(item, slice) else list(item)
        kind = self._ref.kind
        # A name may be written in the wrong way, such as "18" for 18.
        found = self._found()
        run = run_of(item) if isinstance(item, str) else None
        if run is not None and run[0] and 0 < run[2] - run[1] < len(found):
            # A run counts numbers only, so the hint names each place of "A1..A3".
            listed = [f"{run[0]}{n}" for n in range(run[1], run[2] + 1)]
        keys = list(dict.fromkeys(found[str(i)] for i in listed if str(i) in found))
        hint = self._use("" if len(listed) == 1 else " for each line, in parentheses")
        if keys and len(keys) == len(listed):
            hint = Hint("write ", self._lines_code(keys))
        if isinstance(item, list | range | slice):
            label = f"names several {kind}s in one item"
            raise UnknownName("unknown-part", where(), label, hint)
        missing = [i for i in listed if str(i) not in found]
        text = ", ".join(repr(i) for i in (missing[:1] or listed))
        if run is not None:
            text = _token(item)
        self._unknown(f"[{text}]", where(), hint)

    def _unknown(self, text: str, at: Where, hint: Words | None = None) -> NoReturn:
        label = f"{self.tag} has no {py_name(self.tag)}{text}"
        raise UnknownName("unknown-part", at, label, hint or self._use())

    def _use(self, each: str = "") -> Hint:
        """Return what to write in place of a name that there is none of. *each* goes after "one"."""
        raise NotImplementedError

    def __call__(
        self, *labels: object, color: object = None, gauge: object = None, kind: object = None
    ) -> Self:
        if spoiled(self):
            return self
        details = {"color": color, "gauge": gauge, "kind": kind}
        misused_point(py_name(self.tag), self._ref.kind, labels, self._write_one(), **details)
        return self

    def __invert__(self) -> Self:
        if spoiled(self):
            return self
        misused_point(py_name(self.tag), self._ref.kind, "~", self._write_one())
        return self

    def _write_one(self) -> Hint:
        """Return what a hint says to write for the whole strip or cable: one of its places.

        A row never names the whole, so the hint never says to write it.
        """
        return Hint(f"name one {self._ref.kind} of {py_name(self.tag)}")


def _is_marking(marking: object, wrong: Callable[[str, str], None]) -> TypeGuard[int | str]:
    """Say whether *marking* is a number or a string that is not blank, and report it if not."""
    if type(marking) is int or isinstance(marking, str) and marking.strip():
        return True
    hint = "write each marking as a number or a string"
    if isinstance(marking, float):
        hint = 'write a marking that has a dot in quotes, such as "1.10"'
    wrong(f"{shown(marking)} is not a marking", hint)
    return False


def _bracket(marking: int | str) -> str:
    """Return how a row names a place marked *marking* in brackets: "[7]" or '["1.1"]'.

    A marking is written as a drawing file writes it, so that a hint can be pasted.
    """
    return f"[{json.dumps(marking, ensure_ascii=False)}]"


def dot_name(owner: object, marking: str) -> str | None:
    """Return the name that a row writes after a dot for *marking*, such as BU_WH for BU/WH.

    It is None when Python cannot read that name from *owner*. A row then
    writes the marking in brackets.
    """
    # Python normalizes the names in a file in this way.
    text = unicodedata.normalize("NFKC", marking)
    name = "".join(c if f"_{c}".isidentifier() else "_" for c in text)
    if name.startswith("_") or not name.isidentifier() or iskeyword(name) or _reads(owner, name):
        return None
    return name


def _reads(owner: object, name: str) -> bool:
    """Say whether a dot after *owner* reads *name* already, as `hasattr()` would.

    A dot that names nothing returns a stand-in with a finding
    (`device.stands_in`), so `hasattr()` can't tell.
    """
    if hasattr(type(owner), name) or name in vars(owner):
        return True
    if not isinstance(owner, Places) or "_rec" not in vars(owner):
        return False
    try:
        return owner._find(name) is not None
    except AttributeError:
        return False


def _token(marking: object) -> str:
    """Return how a drawing file writes *marking*: 6, or "6.3" with its quotes."""
    if isinstance(marking, int | str) and not isinstance(marking, bool):
        return json.dumps(marking, ensure_ascii=False)
    return repr(marking)


def _runs(markings: Sequence[int | str]) -> str:
    """Return *markings* as a hint lists them, with "1 to 4" for three or more numbers in a row."""
    out: list[str] = []
    run: list[int] = []

    def close() -> None:
        if len(run) > 2:
            out.append(f"{run[0]} to {run[-1]}")
        else:
            out.extend(map(str, run))
        run.clear()

    for marking in markings:
        if type(marking) is int and run and marking == run[-1] + 1:
            run.append(marking)
            continue
        close()
        if type(marking) is int:
            run.append(marking)
        else:
            out.append(_token(marking))
    close()
    return ", ".join(out)
