"""Terminal strips: the groups of a strip, the part classes of its terminals, and the strip itself."""

from __future__ import annotations

import ast
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import MISSING, dataclass, field, fields, replace
from difflib import get_close_matches
from functools import cached_property
from types import MethodType
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Never,
    NoReturn,
    Self,
    TypeAlias,
    cast,
    get_args,
    overload,
)

from ferrule.carets import assigned_value, line_of, repeated
from ferrule.class_facts import TERMINAL_FACTS, TerminalKind, fact_example, is_marking_list
from ferrule.context import current, user_frame, where
from ferrule.device import (
    Ref,
    _arg_places,
    _check_calls,
    _class_statement,
    _declarer,
    _in_body,
    _on_line,
    check_class_line,
    check_fact_texts,
    check_facts,
    check_plain,
    class_key,
    mixin_keywords,
    mount_on,
    read_statement,
    report_class,
    report_faces,
    spoiled,
)
from ferrule.findings import Frame, PartError, UnknownName, Where, count, site
from ferrule.hints import Code, Hint, Named, Words, code_list, py_name, spread
from ferrule.markings import (
    NOTE_HINT,
    GroupTerminalRef,
    PartLine,
    Places,
    StartRef,
    TerminalRef,
    _bracket,
    _is_marking,
    _note_part,
    _runs,
    _token,
    dot_name,
)
from ferrule.names import call_node, declared_text, node_where
from ferrule.parts import Attach, Connector, Pin, Terminal
from ferrule.project import (
    DeviceRec,
    RecordedProject,
    declare_inside,
    dotted,
    part_name,
)
from ferrule.quantities import Wrong, number, one_line, shown

WIRES = 2
"""How many wires a terminal accepts when neither the drawing nor its part says."""

# A run on a strip with levels, such as "6.3..8.3": the position and the level of each end.
_LEVEL_RUN = re.compile(r"^(\d+)\.(\d+)\.\.(\d+)\.(\d+)$")

PLAIN_COLOR = "gray"
"""The color of a terminal block when the drawing writes none."""


@dataclass(frozen=True)
class TerminalPart:
    """What the part class of a strip's terminals states about its part.

    `part`, `maker` and `catalog` are the part facts of the class. `generic` is the
    first class up the MRO that states no part number, such as "Terminals".
    `part_class` is the class's module and qualified name. `wires` is how
    many wires the terminal accepts, `levels` how many levels it has, `kind`
    what it is, and `amps` the current that it carries. `jumpers` lists each
    jumper bar that fits it as its number of poles and its part number,
    from the shortest. `colors` lists each color as its name and its order
    number, in the order of the class. Each rating is None, or empty,
    when the class doesn't state it. `part_at` and `wires_at` are where the
    class states `part` and `wires`, for a finding.
    """

    part: str
    maker: str | None
    catalog: str | None
    generic: str
    part_class: str
    wires: int | None = None
    levels: int | None = None
    kind: TerminalKind | None = None
    amps: float | None = None
    jumpers: tuple[tuple[int, str], ...] = ()
    colors: tuple[tuple[str, str], ...] = ()
    part_at: Where | None = None
    wires_at: Where | None = None

    @property
    def comes_in(self) -> list[str]:
        """The colors that the part comes in, the color of a block with none written first."""
        return list(dict.fromkeys([PLAIN_COLOR, *(color for color, _ in self.colors)]))

    def order(self, color: str | None) -> str:
        """Return the number that the BOM lists for a block of *color*, or of no written color."""
        return dict(self.colors).get(color or PLAIN_COLOR, self.part)


class _Group:
    """A group of a strip that a row may name after a dot, such as the bank `TB2.P`.

    The strip takes each group out of the class body and answers
    `__getattr__` for it. Only a type checker reads `__get__` here. It says
    that a group written in a class body is a terminal on a strip of that class.
    """

    if TYPE_CHECKING:

        @overload
        def __get__(self, strip: Strip, owner: type[Any]) -> TerminalRef: ...
        @overload
        def __get__(self, strip: object, owner: type[Any]) -> Self: ...
        def __get__(self, strip: object, owner: type[Any]) -> Self | TerminalRef: ...

    # What the call gives that the group has no place for, by its keyword or its index.
    _stray: tuple[tuple[int | str, object], ...] = ()

    def _take(self, *given: object, **words: object) -> None:
        """Keep what the call gives, as `__init__`, so that a wrong call stops no run.

        A value with no place, such as the name in `Bank("P", 6)`, goes into
        `_stray`, and the strip reports it.
        """
        own = fields(cast(Any, self))
        names = [f.name for f in own if not f.kw_only]
        values = {f.name: None if f.default is MISSING else f.default for f in own}
        values |= dict(zip(names, given, strict=False))
        stray: list[tuple[int | str, object]] = []
        stray += list(enumerate(given))[len(names) :]
        for word, value in words.items():
            if word in values and word not in names[: len(given)]:
                values[word] = value
            else:
                stray.append((word, value))
        # A class can define a rating as a property by mistake. Assigning to a property raises
        # AttributeError.
        vars(self).update(values)
        object.__setattr__(self, "_stray", tuple(stray))


@dataclass(frozen=True)
class Bank(_Group):
    """Terminals of a strip that are jumpered together, so they are one point: `P=Bank(6)`.

    The keyword or the attribute that the strip writes it under is its name,
    so a row names this one `TB2.P`. A number is how many terminals there
    are. A list holds the marking of each one, and may repeat a marking:
    `N=Bank([3] * 9)`. A part class with a count gives the bank its terminals
    and their part: `P=Bank(KN_T12(10))`. Each terminal
    accepts the `wires` of its part, or two when it has no part or the part
    states none. `P=Bank(6, wires=4)` sets another number. `level=` is the
    level of the block that the bank is on. Level 1 is the bottom, nearest
    the DIN rail. `stop_after=True` puts an end stop after the bank.
    """

    size: int | Sequence[int | str] | Terminals
    wires: int | None = field(default=None, kw_only=True)
    level: int = field(default=1, kw_only=True)
    stop_after: bool = field(default=False, kw_only=True)

    if not TYPE_CHECKING:
        # A type checker reads the fields. The drawing's call goes through `_take`.
        __init__ = _Group._take


@dataclass(frozen=True)
class Terminals(_Group):
    """Separate terminals of a strip: `T=Terminals(10)`, or `T=Terminals([12, 30, "GND"])`.

    A number is how many there are. A list holds the marking of each one.
    Each accepts the `wires` of its part, or two when the part states none.
    `Terminals(4, wires=4)` sets another number. `level=` and `stop_after=`
    say what they say on a `Bank`.

    A part class of a terminal is a subclass that states `part`, `maker` and
    `catalog` as a device's part class does, and its ratings as plain
    class attributes:

    - `wires`, how many wires each terminal accepts;
    - `levels`, how many levels the block has;
    - `kind`, one of "plain", "fuse", "disconnect" and "ground";
    - `jumpers`, the part number of each jumper bar that fits it, by its
      number of poles, such as `{2: "KN-2J12", 10: "KN-10J12"}`;
    - `amps`, the current that it carries;
    - `colors`, the order number of each color, such as
      `{"red": "KN-T12RED-100"}`.

    `T=Terminals(KN_T12(10))` is ten separate terminals of that part, and
    `P=Bank(KN_T12(10))` is a bank of them. `KN_T12(10, "red")` is ten red
    ones. With no color written, a block is gray. A rating that does not
    parse is a `part-class` finding at its line, and the build leaves out
    each strip that has a block of the class.
    """

    size: int | Sequence[int | str] | Terminals
    color: str | None = None
    wires: int | None = field(default=None, kw_only=True)
    level: int = field(default=1, kw_only=True)
    stop_after: bool = field(default=False, kw_only=True)

    if not TYPE_CHECKING:
        # A type checker reads the fields. The drawing's call goes through `_take`.
        __init__ = _Group._take

    part: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    levels: ClassVar[int | None] = None
    kind: ClassVar[TerminalKind | None] = None
    jumpers: ClassVar[Mapping[int, str] | None] = None
    amps: ClassVar[float | None] = None
    colors: ClassVar[Mapping[str, str] | None] = None
    # What the part class states, parsed at the class statement. None for a class with no part.
    _rated: ClassVar[TerminalPart | None] = None
    # The line of the class statement, and its mistake (`ferrule.device.read_statement`).
    _class_at: ClassVar[Where | None] = None
    _mistake: ClassVar[PartError | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        taken = mixin_keywords(cls, Terminals, kwargs)
        super().__init_subclass__(**{k: v for k, v in kwargs.items() if k in taken})
        unread = [name for name in kwargs if name not in taken]
        if "_class_at" not in vars(cls):
            # The copy that `@dataclass(slots=True)` makes is read already. Its slots are no facts.
            read_statement(cls, _class_statement(), lambda: cls._read_class(unread))

    @classmethod
    def _read_class(cls, options: Iterable[str]) -> None:
        """Read what the class states about its part. Raise PartError for a mistake.

        The class line accepts no keyword, so each of *options* is a mistake.
        """
        check_class_line(cls, options)
        check_fact_texts(cls)
        for name in ("size", "color", "level", "stop_after"):
            if name in vars(cls):
                raise _in_body(
                    cls,
                    name,
                    f"a part class does not state its {name}",
                    f"remove {name}, and write it where a strip uses the part",
                )
        for name in TERMINAL_FACTS:
            check_plain(cls, name, fact_example(name))
        cls._rated = _terminal_part(cls)


def _terminal_part(cls: type[Terminals]) -> TerminalPart | None:
    """Return what *cls* states about its part, or raise PartError for a rating that is wrong.

    A class that sets its own `part` is another part, and it inherits none of
    the ratings of the class above it. A class that keeps the part
    number of the class above it states no rating of its own. What a plain
    mixin before that class states counts as stated in the body. Python hides
    a rating of a mixin after `Terminals`, so that is a mistake.
    """
    mro = cls.__mro__
    above = next(k for k in mro[1:] if issubclass(k, Terminals))
    own: dict[str, Any] = {}
    for k in reversed(mro[: mro.index(above)]):
        own |= vars(k)
    stated = [name for name in TERMINAL_FACTS if name in own]
    unset = [name for name in TERMINAL_FACTS if name not in own and getattr(cls, name) is None]
    for k in mro[mro.index(Terminals) + 1 :]:
        if lost := [name for name in unset if vars(k).get(name) is not None]:
            label = f"{{kind}} doesn't get the {lost[0]} of {k.__name__}, which stands after "
            hint = f"write {k.__name__} first: class {{kind}}({k.__name__}, {above.__name__})"
            raise _in_body(cls, lost[0], label + above.__name__, hint)
    if "part" not in own:
        if stated and cls.part is None:
            raise _in_body(
                cls,
                stated[0],
                "the class states no part number, and a rating describes one part",
                'write part = "..." in the class too',
            )
        if stated:
            raise _in_body(
                cls,
                stated[0],
                f"the class keeps the part number {cls.part}, so it keeps that part's ratings too",
                "write the rating in the class that states the part number, or give this class a "
                "part number of its own",
            )
        return cls._rated
    check_facts(cls, stated)
    part = own["part"]
    if part is None:
        return None
    generic = next(c for c in mro if issubclass(c, Terminals) and c.part is None)
    amps = None if own.get("amps") is None else number("amps", own["amps"])
    assert not isinstance(amps, Wrong)
    rated = TerminalPart(
        part=part,
        maker=cls.maker,
        catalog=own.get("catalog"),
        generic=generic.__name__,
        part_class=class_key(cls),
        wires=own.get("wires"),
        levels=own.get("levels"),
        kind=next((k for k in get_args(TerminalKind) if k == own.get("kind")), None),
        amps=amps,
        jumpers=tuple(sorted((own.get("jumpers") or {}).items())),
        colors=tuple((own.get("colors") or {}).items()),
        part_at=line_of(_declarer(cls, "part")[0], "part"),
        wires_at=line_of(_declarer(cls, "wires")[0], "wires") if "wires" in own else None,
    )
    # A variant with its own part number states its own catalog text, or has none.
    if "catalog" not in own:
        cls.catalog = None
    return rated


def _wrong_blocks(value: object) -> list[type[Terminals]]:
    """Return each part class with a mistake that *value* names.

    *value* is a group of a strip, such as `Bank(KN_T12(6))`, or its `part`.
    """
    cls = value if isinstance(value, type) else type(value)
    wrong = [cls] if issubclass(cls, Terminals) and cls._mistake is not None else []
    return wrong + (_wrong_blocks(value.size) if isinstance(value, Bank | Terminals) else [])


@dataclass(frozen=True)
class Seat:
    """Where a terminal is on its strip, and the color of its block.

    `position` is the number of its block, from 1 at the left. `level` is
    its level on the block, from 1 at the bottom. `color` is None when the
    drawing writes none.
    """

    position: int
    level: int = 1
    color: str | None = None


@dataclass(frozen=True)
class BankRec:
    """A bank as a strip records it.

    `marks` holds the marking of each terminal, in order, and `first` is
    where the first one is. `wires` is how many wires each terminal accepts.
    It is infinite after a mistake in `wires=`. `part` is what the part
    class of its terminals states, or None. `at` is where the drawing writes
    the bank's name.
    """

    name: str
    marks: tuple[int | str, ...]
    wires: float
    part: TerminalPart | None = None
    first: Seat = Seat(1)
    at: Where | None = None


@dataclass(frozen=True)
class Comb(_Group):
    """A comb that joins the bank before it to the bank after it: `J=Comb()`.

    The two banks are the ones beside it on its level, which is level 1
    unless it states `level=`. A comb takes no position on the strip.
    """

    level: int = field(default=1, kw_only=True)

    if not TYPE_CHECKING:
        # A type checker reads the fields. The drawing's call goes through `_take`.
        __init__ = _Group._take


@dataclass(frozen=True)
class Spare:
    """A terminal that `.spare()` marks, because one of its sides is empty on purpose.

    `part` is the part of the terminal, such as "[6]", whether a bank holds it
    or not. `text` is how a row names the terminal, such as `TB[6]`. `where`
    is the place of the marking in the `.spare()` call. `token` is how the
    call writes it.
    """

    part: str
    text: str
    where: Where
    token: str


def _holds_stand_in(value: object) -> bool:
    """Say whether a group of a strip holds a stand-in, such as `Bank(KN_T12(TB.nope))`.

    A finding reports the stand-in already, so the strip reports nothing more.
    """
    if isinstance(value, Bank | Terminals):
        # A class with slots keeps no value in `vars()`.
        given = [getattr(value, f.name) for f in fields(value)]
        return spoiled([*given, value._stray]) or _holds_stand_in(value.size)
    return isinstance(value, Comb) and spoiled([value.level])


@dataclass(frozen=True)
class GroupPlace:
    """Where the drawing writes one group of a strip, and each part of it that a finding marks.

    A finding about the group puts its caret on one of these spans. They come
    from the syntax tree of the source.
    - `name` is the group's name.
    - `item` is its value, such as `Bank(KN_T12(10), wires=3)`.
    - `words` holds each argument of that call, by its keyword or its index.
    - `inner` is the size that the call writes, such as `KN_T12(10)`.
    - `inner_called` and `inner_words` are the class name and the arguments
      of that inner call.
    - `color` is the color of the part.

    Each is None, or missing, when the source doesn't write it there, as for
    a group that a variable holds.

    When the build can't find the group in the source, every span is the
    whole strip, and `lead` names the group in the label instead, such as
    "P: ". Two groups with one mistake then keep two findings. `in_class` is
    True for a group that a class body writes.
    """

    item: Where
    name: Where
    words: Mapping[int | str, Where] = field(default_factory=dict)
    inner: Where | None = None
    inner_called: Where | None = None
    inner_words: Mapping[int | str, Where] = field(default_factory=dict)
    color: Where | None = None
    lead: str = ""
    in_class: bool = False

    def write(self, name: str, text: str) -> str:
        """Return how the drawing writes *text* under *name*: "P=Bank(6)", or "P = Bank(6)"."""
        return f"{name} = {text}" if self.in_class else f"{name}={text}"


_At: TypeAlias = Callable[[ast.expr | ast.keyword], Where]


def _group_place(node: ast.expr, name: Where, at: _At, *, in_class: bool) -> GroupPlace:
    """Return the place of the group whose value is *node*, with *at* placing a node."""
    size = _argument(node, 0, "size")
    inner = size if isinstance(size, ast.Call) else None
    color = _argument(inner or node, 1, "color")
    return GroupPlace(
        item=at(node),
        name=name,
        words=_words(node, at),
        inner=None if size is None else at(size),
        inner_called=None if inner is None else at(inner.func),
        inner_words=_words(inner, at),
        color=None if color is None else at(color),
        in_class=in_class,
    )


def _words(node: ast.expr | None, at: _At) -> dict[int | str, Where]:
    """Return where the call *node* writes each argument. A node that is no call has none."""
    if not isinstance(node, ast.Call):
        return {}
    placed: dict[int | str, Where] = {i: at(arg) for i, arg in enumerate(node.args)}
    return placed | {k.arg: at(k) for k in node.keywords if k.arg is not None}


def _argument(node: ast.expr | None, index: int, keyword: str) -> ast.expr | None:
    """Return the argument of the call *node* at *index*, or the one named *keyword*."""
    if not isinstance(node, ast.Call):
        return None
    given = node.args[index] if len(node.args) > index else None
    return next((k.value for k in node.keywords if k.arg == keyword), given)


def _call_places(
    project: RecordedProject, called: str
) -> tuple[dict[str, GroupPlace], list[Where]]:
    """Return where the running call to *called* writes each keyword, and each argument after the tag.

    Return no places when the call can't be found. A keyword that the call
    unpacks from a dict with `**` has no place.
    """
    frame = user_frame()
    found = call_node(project, frame, called) if frame is not None else None
    if frame is None or found is None:
        return {}, []
    source, call = found
    file = frame.f_code.co_filename

    def at(node: ast.expr | ast.keyword) -> Where:
        return node_where(source, file, node)

    places = {}
    for keyword in call.keywords:
        if keyword.arg is not None:
            name = replace(at(keyword), length=len(keyword.arg))
            places[keyword.arg] = _group_place(keyword.value, name, at, in_class=False)
    return places, [at(arg) for arg in call.args[1:]]


def _class_place(owner: type, name: str) -> GroupPlace | None:
    """Return where the body of *owner* assigns *name*, or None when it can't be found."""
    found, target = assigned_value(owner, name), line_of(owner, name)
    if found is None or target is None:
        return None
    return _group_place(found[0], target, found[1], in_class=True)


def _is_stated(name: str, value: object) -> bool:
    """Say whether the body of a strip class writes *value* under *name* as a group.

    A value that is no group counts too, so that a misspelled word or a bare
    number is a finding. A method, a face and a private name don't count.
    """
    if name in ("part", "color"):
        return False
    if isinstance(value, _Group):
        return True
    if name in _STRIP_WORDS:
        return False
    methods = property | cached_property | classmethod | staticmethod
    if name.startswith("_") or isinstance(value, Attach | methods):
        return False
    return not callable(value) or (isinstance(value, type) and issubclass(value, Terminals))


class _Reporter:
    """Reports the mistakes in one group of a strip, and says whether it has any.

    A check that compares groups skips a group with a mistake, so that one
    mistake has one finding.
    """

    def __init__(self, project: RecordedProject, place: GroupPlace) -> None:
        self.project = project
        self.place = place
        self.used = False
        self._said: set[tuple[str, Where]] = set()

    def __call__(
        self, label: str, hint: str, at: Where | None = None, /, *, code: str = "strip-item"
    ) -> None:
        """Report *label* at *at*, or at the whole group, with *hint* as the fix."""
        self.used = True
        at = at or self.place.item
        if (label, at) in self._said:
            # Two checks can find one mistake, such as a marking twice in a list and in a bank.
            return
        self._said.add((label, at))
        frame = site(at, f"{self.place.lead}{label}")
        self.project.report(code, frame, hint=hint)


@dataclass(frozen=True)
class _Read:
    """One group of a strip, read from what the drawing writes.

    `name` is the group's name, and `kind` the class that says what it is.
    `marks` is how many terminals it has, or their markings. `wires` is how
    many wires each accepts, or None after a mistake. `part` is what the part
    class of its terminals states, and `color` the color of its blocks.
    `wrong` reports a mistake in the group.
    """

    name: str
    kind: type[Bank | Terminals | Comb]
    wrong: _Reporter
    level: int = 1
    marks: int | Sequence[int | str] = 0
    wires: int | None = None
    part: TerminalPart | None = None
    color: str | None = None
    stop_after: bool = False

    @property
    def size(self) -> int:
        """The number of terminals of the group."""
        return self.marks if isinstance(self.marks, int) else len(self.marks)

    @property
    def block(self) -> str:
        """The block that its terminals are on, as a message names it: "a red KN-T12"."""
        if self.part is None:
            return "a block with no part"
        return f"a {self.color or PLAIN_COLOR} {self.part.part}"


@dataclass(frozen=True)
class _Rated:
    """What a part class of terminals states, and the name of the class for a message."""

    called: str
    states: TerminalPart


# What a strip class states about itself. No group can have one of these names.
_STRIP_WORDS = ("part", "color", "maker", "catalog")
# The words that the drawing writes on a group, and not on the strip.
_GROUP_WORDS = ("wires", "level", "stop_after")
# The part class in a hint when the drawing names none. The core names no maker's part.
_BLOCK = "MyBlock"
# How many free terminals the hint for a row that names a whole strip lists.
_LISTED = 8
# The verbs of a device or a strip. A group with one of these names would read as the verb.
_VERBS = ("pin", "spare", "mount")


class Strip(Places):
    """A terminal strip: `Strip("TB2", P=Bank(6), T=Terminals(10))`.

    Each keyword names a group of terminals: a `Bank`, `Terminals`, or a
    `Comb` between two banks. The name says what the group is for, such as
    `V24=Terminals(1)`. The name of a group of one terminal names that
    terminal, so `TB2.V24` is `TB2[1]` when V24 is the first group.
    Terminals are numbered left to right, in the order of the groups. A list
    in `Terminals([12, "GND"])` or `Bank([3, 3])` gives the terminals their
    own markings. Counted terminals are numbered by their place on the
    strip. `TB2.P` is a bank, `TB2[7]` is one terminal, and `TB2.GND` is the
    terminal marked GND. Each is one point. `TB2[7, 8]` is short for the
    tuple `(TB2[7], TB2[8])`. The run `TB2["7..9"]` is short for
    `(TB2[7], TB2[8], TB2[9])`. A row never names the whole strip `TB2`,
    because each line needs a terminal or a bank. In a row, the build picks
    the terminal for a bank such as `TB2.P`. A row can also name one
    terminal of a bank, such as `TB2[3]` or `TB2["1.1"]`. The wire then
    lands on that terminal. The terminal is still on the bank's point. A
    strip with no groups has a name and a location only.

    A strip that you use more than once is a class, with its groups as
    attributes:

        class Sensors16(Strip):
            part = KN_TL14
            P = Bank(16, level=1)
            N = Bank(16, level=2)
            S = Terminals(16, level=3)

        X1 = Sensors16("X1")

    A subclass adds its groups after those of its class, unless the strip is
    a part that you buy whole (below). A keyword of the call adds a group
    too, or replaces the group of that name. `part` is the part of each group
    that names none, and `color` is the color of those blocks. A call may
    write both as keywords.

    Each level counts its positions from 1. Level 1 is the bottom, nearest
    the DIN rail. On a strip whose blocks have levels, a counted terminal is
    marked position.level, such as 5.3, and a row names it `X1["5.3"]`.

    A part class of a strip names a part that you buy whole, such as a
    ZIPLink module. It states `part` as text, with `maker` and `catalog`, as
    a device's part class does, and its terminals as groups. The groups of a
    declaration or of a subclass then replace the groups of the class,
    because they only say how you divide up the part's terminals. They must
    hold as many terminals as the class. A class attribute
    `Attach(kind=...)` is a socket face that holds every terminal, numbered
    by its place on the strip from 1. A face may list the markings of the
    terminals that it holds instead, and a terminal of a bank that the class
    states may be one of them. A bank that a declaration or a subclass writes
    on such a strip is `strip-item`. `.mount()` puts a device's plug into the face, as
    `Device.mount` does, and a wire to a pin of that plug lands on the
    terminal under it. When a pre-made cable joins the face to a card, a
    declaration with no groups marks each terminal with the name of the card
    pin that reaches it, as a ZIPLink label sheet does. A row may still name
    a terminal of a strip part by its number, as `ZL1[12]` names the
    terminal marked X1.

    A field box is such a part: `class Box4(Strip, connector=M12_4)` names
    the connector of its ports on its class line, as a sensor does, and
    each port is a face of kind "connector" that lists its terminals with
    their pin numbers. A sensor mounts into a port by its keyword:
    `Box4("BOX1").mount(HomeRun(), port1=PX1)`. When a pre-made cable such
    as a home run plugs into the box with loose leads at its far end, a
    row's wire to a pin of the sensor lands on the lead of the cable at
    that place (`ferrule.resolve`). With no such cable, it lands on the
    terminal under the pin.
    """

    part: ClassVar[str | type[Terminals] | None] = None
    color: ClassVar[str | None] = None
    maker: ClassVar[str | None] = None
    catalog: ClassVar[str | None] = None
    _part_line: ClassVar[PartLine | None] = None
    # What the class and its bases write under each group's name, and the class that writes it.
    _stated: ClassVar[dict[str, tuple[Any, type[Strip]]]] = {}
    _class_at: ClassVar[Where | None] = None
    # The class that states a part bought whole, and how many terminals it gives the part.
    _holds: ClassVar[tuple[str, int] | None] = None
    # Whether a subclass of that class groups the terminals in its own way.
    _regrouped: ClassVar[bool] = False
    # The connector of the part's ports, from `connector=` on the class line.
    _connector: ClassVar[Connector | None] = None
    # The mistake of the class statement (`ferrule.device.read_statement`).
    _mistake: ClassVar[PartError | None] = None

    def __init_subclass__(cls, connector: Connector | None = None, **kwargs: Any) -> None:
        taken = mixin_keywords(cls, Strip, kwargs)
        super().__init_subclass__(**{k: v for k, v in kwargs.items() if k in taken})
        stated: dict[str, tuple[Any, type[Strip]]] = {
            n: (v, cls) for n, v in vars(cls).items() if _is_stated(n, v)
        }
        for name in stated:
            # `__getattr__` answers for a group, so the class keeps no attribute of its name.
            # A group called `spare` then hides no method. A class with a mistake needs this
            # too, so that a row that names a group of a left-out strip adds no finding.
            delattr(cls, name)
        unread = [name for name in kwargs if name not in taken]
        read_statement(cls, _class_statement(), lambda: cls._read_class(stated, connector, unread))

    @classmethod
    def _read_class(
        cls,
        stated: dict[str, tuple[Any, type[Strip]]],
        connector: object,
        options: Iterable[str],
    ) -> None:
        """Check the class statement and keep what it states. Raise PartError for a mistake.

        *stated* holds what the body writes as groups. *options* are the
        keywords of the class line that nothing reads.
        """
        check_class_line(cls, options, "connector")
        if connector is not None:
            if not isinstance(connector, Connector):
                raise _on_line(
                    cls,
                    "connector",
                    f"{shown(connector)} is not a connector",
                    "give connector= a connector, such as M12_4, with no quotes",
                )
            _check_calls(cls, [connector])
            cls._connector = connector
        # `part` may be the part class of the terminals. Then it is no fact of the strip itself.
        whole = cls.part is None or isinstance(cls.part, str)
        check_fact_texts(cls, ("part", "maker", "catalog") if whole else ("maker", "catalog"))
        if whole:
            _note_part(cls)
        else:
            cls._part_line = None
        above = _strip_parents(cls)
        bought = _is_bought(cls)
        groups = any(isinstance(value, _Group) for value, _ in stated.values())
        # The terminals of a part are fixed. So the groups of its subclass divide them up in
        # another way, as the groups of a call do, and add none.
        cls._stated = stated if groups and any(map(_is_bought, above)) else cls._stated | stated
        if not bought:
            cls._holds, cls._regrouped = None, False
        elif "part" in vars(cls) or any(isinstance(v, Attach) for v in vars(cls).values()):
            cls._holds = (cls.__name__, _count([value for value, _ in cls._stated.values()]))
            cls._regrouped = False
        elif groups:
            cls._regrouped = True

    def __init__(
        self,
        tag: str,
        /,
        *unnamed: Never,
        part: type[Terminals] | None = None,
        color: str | None = None,
        **groups: Bank | Terminals | Comb,
    ) -> None:
        self.where = where()
        project = current()
        cls = type(self)
        if cls._mistake is not None:
            report_class(cls)
            self._dead = True
            return
        values = [*unnamed, *(value for value, _ in cls._stated.values()), *groups.values()]
        if spoiled([tag, part, color, values]) or any(map(_holds_stand_in, values)):
            # A finding reports the value, and the strip is left out with no finding of its own.
            self._dead = True
            return
        if isinstance(tag, str):
            project.report_colon(tag, self.where, f'"{tag}"', f'Strip("{tag.replace(":", "")}")')
        self.tag = tag = project.stated_name(tag, self.where, example='Strip("TB1")')
        if not project._locations:
            # The build leaves the strip out, and every statement that names it.
            project.report(
                "outside-location",
                site(
                    self.where,
                    "declared outside a Location block, so nothing says where it is mounted",
                ),
                hint=declare_inside(
                    project, self, tag, declared_text(project, user_frame(), cls.__name__)
                ),
            )
            self._dead = True
            return
        self.location = project._locations[-1]
        for other in project.strips:
            if other.tag == tag and other.location is self.location:
                project.report(
                    "duplicate-tag",
                    site(self.where, token=f'"{tag}"'),
                    site(other.where, token=f'"{tag}"'),
                    problem=f"The strip {tag} is declared twice in {self.location.name}.",
                    hint="give each strip in a location its own tag",
                )
                break
        # When the call gives no groups, no part and no color, every mistake is in the class. The
        # findings then name the class that writes the groups, and its strips share them.
        self._by_class = not groups and (*unnamed, part, color) == (None, None)
        writers = [owner for _, owner in cls._stated.values()] if self._by_class else []
        self._called = next((c for c in cls.__mro__ if c in writers), cls).__name__
        self._named = self._called if self._by_class else tag
        self._clear()
        # The terminals that `.spare()` marks, by their part.
        self._spares: dict[str, Spare] = {}
        # Whether the call or a subclass groups the terminals of a part bought whole. A card's
        # labels never replace those groups.
        self._call_groups = bool(groups)
        self._own_groups = self._call_groups or cls._regrouped
        # Whether the strip took a card's labels (`_take_card_labels`).
        self._labeled = False
        readable = _check_class(project, cls, self.where)
        read = self._read_groups(project, unnamed, part, color, groups)
        if read is None or not readable:
            # A group can't be read, so the strip is left out, with each row that names it.
            self._dead = True
            return
        parts = self._lay_out(project, read)
        if self._own_groups:
            self._check_count(project, read, None if groups else cls)
        self._rec = DeviceRec(
            places=self,
            tag=tag,
            type="Strip",
            description=None,
            part=cls.part if isinstance(cls.part, str) else None,
            location=self.location,
            options={} if cls._connector is None else {"connector": cls._connector},
            pins={name: made.pins[0] for name, made in parts.items()},
            parts=dict(parts),
            leads={},
            links=(),
            drawn_as=None,
            where=self.where,
            maker=cls.maker,
            catalog=cls.catalog,
        )
        self._fill_faces(project, read)
        project.strips.append(self)

    def _check_count(
        self, project: RecordedProject, read: Sequence[_Read], writer: type[Strip] | None
    ) -> None:
        """Report groups that hold another number of terminals than the part bought whole.

        *writer* is the class of the strip when a class writes the groups. The
        finding is then at the class. A group with a mistake has a finding of
        its own.
        """
        called, has = type(self)._holds or ("", 0)
        held = sum(g.size for g in read)
        if not has or held == has or any(g.wrong.used for g in read):
            return
        owners = [owner for _, owner in writer._stated.values()] if writer else []
        project.report(
            "strip-item",
            site(
                (owners[0]._class_at if owners else None) or self.where,
                f"{called} has {has} terminals, and the groups hold {held}",
            ),
            hint="mark each terminal of the part once, in order, or leave the groups out",
        )

    @property
    def _is_part(self) -> bool:
        """Say whether the strip is a part that you buy whole, such as a ZIPLink module."""
        return _is_bought(type(self))

    def _clear(self) -> None:
        """Set what `_lay_out` fills from the groups of the strip to empty."""
        self._banks: list[BankRec] = []
        self._combs: list[tuple[str, str]] = []
        # The wire limit of each separate terminal.
        self._wires: dict[str, int] = {}
        # What the part class states, for each separate terminal of a group that has one.
        self._terminal_parts: dict[str, TerminalPart] = {}
        # Where each separate terminal is on the strip.
        self._seats: dict[str, Seat] = {}
        # The parts of the terminals of each group of separate terminals, by its name.
        self._loose: dict[str, list[str]] = {}
        # The part of the terminal of each such group that holds one, by the group's name.
        self._single: dict[str, str] = {}
        self._comb_names: set[str] = set()
        # On a strip with levels, the marking at each position, then at each level there.
        self._blocks: dict[int, dict[int, int | str]] = {}
        # Where the end stops are, as the number of blocks to the left of each one.
        self._stops: tuple[int, ...] = ()
        # Whether each separate terminal has the number of its place.
        self._by_place = True
        self._keys = {}
        # How a row names each terminal of a bank, such as "N1" or '["1.1"]', by its marking.
        self._marks: dict[int | str, str] = {}
        # The names in brackets of the bank markings that would share a name after a dot.
        self._alike: dict[str, list[str]] = {}
        # The part of each separate terminal, and the bank and the marking of each terminal in a
        # bank, by place. They are empty on a strip with levels, where a place holds several.
        self._places: dict[int, str] = {}
        self._banked: dict[int, str] = {}
        self._bank_marks: dict[int, int | str] = {}
        # The part of each card label that a row writes after a dot, such as "[14]" for X3.
        self._dots: dict[str, str] = {}

    def _names_place(self, number: object) -> bool:
        """Say whether *number* names a terminal of a strip part by its place.

        A number in brackets names the place of a strip part's terminal,
        the number printed on the part, whatever its marking. So `ZL1[12]`
        names the terminal marked X1, and a marking is named after a dot,
        such as `ZL1.X1`.
        """
        return self._names_places and type(number) is int

    @property
    def _names_places(self) -> bool:
        """Say whether brackets name a place: on a part that you buy whole, with no levels."""
        return self._is_part and bool(type(self)._stated) and not self._blocks

    def _take_card_labels(self, project: RecordedProject) -> None:
        """Mark each terminal with the name of the card pin that a breakout cable takes to it.

        A ZIPLink module marks its terminals as the label sheet of the card
        does, such as C1, X1 and X2 for a C0-10DD2E-D, with no groups in the
        declaration. The names are the card's own pin names, which its part
        class states. A terminal that no pin reaches keeps its number. A
        group in the declaration wins.

        Each `.mount()` call runs this on every strip, so the labels come
        with the call that joins the strip to the card, whichever of the
        calls that is. A label changes only what the terminal prints and
        the name after a dot. Its part keeps the place in brackets, such
        as "[14]" for X3, so a row that named `ZL1[14]` before the labels
        still lands on that terminal.
        """
        stated = [value for value, _ in type(self)._stated.values()]
        if self._own_groups or len(stated) != 1 or not isinstance(stated[0], Terminals):
            return
        if self._labeled:
            return
        labels = self._card_labels()
        if not labels:
            return
        self._labeled = True
        marking = {key: mark for mark, key in self._keys.items()}
        # A card pin named by a number, such as 5 on a 16-point card, marks its terminal with
        # that number. A row names that terminal by its place, as it names any terminal of a
        # strip part in brackets.
        marks: dict[str, int | str] = {
            key: marking[key] if label is None else int(label) if label.isdecimal() else label
            for place, key in self._places.items()
            for label in (labels.get(place),)
        }
        texts = Counter(str(mark) for mark in marks.values())
        if clash := sorted(text for text, n in texts.items() if n > 1):
            project.report(
                "strip-item",
                site(self.where, f"the card's labels and the strip's numbers both mark {clash[0]}"),
                hint=f"mark the terminals of {self.tag} yourself, with T=Terminals([...])",
            )
            return
        self._keys = {mark: key for key, mark in marks.items()} | {
            mark: key for mark, key in self._keys.items() if key not in marks
        }
        for key, mark in marks.items():
            pin = Pin(key, label=str(mark))
            self._rec.parts[key] = Terminal(pin)
            self._rec.pins[key] = pin
            name = dot_name(self, mark) if isinstance(mark, str) else None
            if name is not None:
                self._dots[name] = key

    def _card_labels(self) -> dict[int, str]:
        """Return the name of the card pin that reaches each place, through a pre-made cable."""
        labels: dict[int, str] = {}
        place_of = {key: place for place, key in self._places.items()}
        for pair in self._rec.faces.values():
            cable = pair.plug
            if pair.socket is not self._rec or not cable.premade:
                continue
            for key, cable_pin in pair.pins():
                for other in cable.faces.values():
                    if other.socket is not cable or other.plug.premade:
                        continue
                    card = dict(other.pins()).get(cable_pin)
                    if card is not None and key in place_of:
                        labels[place_of[key]] = card
        return labels

    def _fill_faces(self, project: RecordedProject, read: Sequence[_Read]) -> None:
        """Give the strip each face that its class declares, with a pin at each place.

        A face that lists no terminals numbers every terminal of the strip
        by its place on the strip, because the part fixes which pin of a plug
        meets which terminal. A face that lists terminals by their markings,
        such as `Attach("1.1", "1.3", "1.4", numbers=["1", "3", "4"])`, meets
        only those. An entry may name a bank. The pin then meets the bank's
        bar. The maker builds a bank that the part class states into the
        part, so a pin of a face may meet one of its terminals.

        A listed marking that no terminal has is `strip-item`, at the face or
        at the call that writes the groups, and the strip gets no such face.
        When a group of the strip has a mistake, that mistake's finding is the
        only one. A face that lists one terminal twice is `strip-item` too, and
        the strip gets no such face.

        A bank that the call or a subclass writes on a part bought whole is
        `strip-item`, and its fix is a jumper wire between separate
        terminals. A face that numbers every terminal leaves out the
        terminals of such a bank. A face that lists them still meets them, so
        a plug lands, and the bank's finding is the only one. A face with
        `plug=True` is a `strip-item` too, and the build reads it as a
        socket: wires land on the socket side of a connection, which is the
        strip.

        *read* holds the groups of the strip.
        """
        faces = _faces(type(self))
        if not faces:
            return
        places = {g.name: g.wrong.place for g in read} if self._by_class else {}
        if self._blocks:
            project.report(
                "strip-item",
                self._leveled_face(
                    max(read, key=lambda g: (g.level, (g.part and g.part.levels) or 1))
                ),
                hint="a plug meets terminals on one level, so leave out level= and use a part with "
                "one level",
            )
            return
        at = dict(self._places)
        if not self._own_groups:
            # A marking with a mistake has its finding already, and no terminal.
            at |= {p: key for p, mark in self._bank_marks.items() if (key := self._marks.get(mark))}
        found = self._found()
        for name, face in faces.items():
            pins = [found.get(pin, "") for pin in face.pins] or [at[p] for p in sorted(at)]
            if lacking := [str(pin) for pin in face.pins if pin not in found]:
                self._rec.lost[name] = face.kind
                if not any(g.wrong.used for g in read):
                    self._lacks(project, name, lacking)
                continue
            if twice := [
                str(pin) for pin in dict.fromkeys(face.pins) if pins.count(found[pin]) > 1
            ]:
                # One terminal can't take two pins of one plug, so the face is left out.
                self._rec.lost[name] = face.kind
                self._repeats(project, name, twice)
                continue
            if face.plug:
                project.report(
                    "strip-item",
                    *self._face_sites(
                        name,
                        f"{self._face_owner(name).__name__}.{name} has plug=True, and a face of a "
                        "strip is a socket",
                    ),
                    hint=f"leave out plug=True on {name}. The face of the cable that goes into it "
                    "has plug=True",
                )
            if face.pins:
                made = face.resolved([(pin,) for pin in pins])
            else:
                made = Attach(*pins, kind=face.kind, numbers=[str(p) for p in sorted(at)])
                made.wrong, made.at = face.resolved([]).wrong, face.at
            made.attr, made.plug = name, False
            report_faces(project, [made])
            self._rec.attach[name] = made
        if not self._own_groups:
            return
        for bank, spots in _by_bank(self._banked).items():
            numbers = ", ".join(map(str, spots))
            project.report(
                "strip-item",
                site(
                    places[bank].item if bank in places else self.where,
                    f"{self._called} takes a plug on each terminal, and the groups put "
                    f"terminals {numbers} in bank {bank}",
                ),
                hint="write the part's terminals as Terminals(...), and join them with wires "
                "where they share a point",
            )

    def _lacks(self, project: RecordedProject, name: str, lacking: list[str]) -> None:
        """Report that the face *name* lists the markings *lacking*, which no terminal has."""
        marks = " and ".join(mark if mark.strip() else _token(mark) for mark in lacking)
        terminals = "terminal" if len(lacking) == 1 else "terminals"
        project.report(
            "strip-item",
            *self._face_sites(
                name,
                f"the face {name} of {self._face_owner(name).__name__} names {marks}, and "
                f"{self._named} has no {terminals} marked {marks}",
            ),
            hint="name each terminal in Attach(...) by its marking",
        )

    def _repeats(self, project: RecordedProject, name: str, twice: list[str]) -> None:
        """Report that the face *name* lists the terminals of the markings *twice* more than once."""
        owner = self._face_owner(name).__name__
        label = f"the face {name} of {owner} lists {' and '.join(twice)} twice"
        project.report(
            "strip-item",
            *self._face_sites(name, label),
            hint="list each terminal once in Attach(...), one for each pin of the plug",
        )

    def _face_owner(self, name: str) -> type:
        """Return the class that declares the face *name*."""
        return next(c for c in type(self).__mro__ if name in vars(c))

    def _face_sites(self, name: str, label: str) -> list[Frame]:
        """Return the places of a mistake *label* about the face *name*.

        It is at the face. When the call writes groups, they may be wrong and
        the class right, so it is at the declaration first. The second frame
        has no label, because one with no caret would become the message.
        """
        at = line_of(self._face_owner(name), name) or type(self)._class_at or self.where
        if not self._call_groups:
            return [site(at, label)]
        return [site(self.where, label), site(at)]

    def _leveled_face(self, group: _Read) -> Frame:
        """Return the place and the label of a face on a strip whose *group* is on blocks with levels.

        The mistake is in the highest class that has a face, the group and
        the part whose levels count. It is at the one of them that this class
        writes.
        """
        cls, label = type(self), "{} takes a plug, and its blocks have levels"
        if not self._by_class:
            return site(self.where, label.format(cls.__name__))
        stated = cls._stated[group.name]
        having = [c for c in cls.__mro__ if issubclass(c, Strip) and _faces(c)]
        having = [c for c in having if c._stated.get(group.name) is stated]
        owner = [c for c in having if group.level > 1 or c.part is cls.part][-1]
        place, face = group.wrong.place, list(_faces(owner))[-1]
        at = line_of(owner, face) or line_of(owner, "part") or owner._class_at or self.where
        if stated[1] is owner:
            at = place.words.get("level", place.item)
        return site(at, label.format(owner.__name__))

    def _read_groups(
        self,
        project: RecordedProject,
        unnamed: Sequence[object],
        part: object,
        color: object,
        groups: Mapping[str, object],
    ) -> list[_Read] | None:
        """Return each group of the strip in order, or None when one can't be read.

        The groups of the class come first, then those of the call. On a part
        that you buy whole, the groups of the call replace those of the class.
        """
        # The classes with no part number that a finding names already.
        self._partless: set[type] = set()
        cls = type(self)
        stated: dict[str, tuple[object, type[Strip] | None]] = {}
        if not (self._is_part and groups):
            stated |= cls._stated
        # `|=` keeps the place of a group that the call replaces.
        stated |= {name: (value, None) for name, value in groups.items()}
        used = [cls.part if part is None else part, *unnamed, *(v for v, _ in stated.values())]
        if wrong := [block for value in used for block in _wrong_blocks(value)]:
            for block in wrong:
                report_class(block)
            return None
        written, extra = _call_places(project, cls.__name__)

        def place_of(name: str, owner: type | None) -> GroupPlace:
            found = written.get(name) if owner is None else _class_place(owner, name)
            # A plain mixin has no `_class_at`.
            at = self.where if owner is None else getattr(owner, "_class_at", cls._class_at)
            at = at or self.where
            return found or GroupPlace(at, at, lead=f"{name}: ", in_class=owner is not None)

        def place_of_default(name: str, given: object) -> GroupPlace:
            """Return where the call states *name*, or the nearest class that does."""
            owner = next(c for c in cls.__mro__ if name in vars(c))
            return place_of(name, owner if given is None else None)

        if unnamed:
            self._unnamed(project, unnamed, extra[0] if extra else self.where)
        part_at, color_at = place_of_default("part", part), place_of_default("color", color)
        for name, given, at in (
            ("part", part, part_at),
            ("color", color, color_at),
            ("part", cls.part, place_of_default("part", None)),
            ("color", cls.color, place_of_default("color", None)),
        ):
            # A part class with a count, such as part=KN_T12(6), means the part.
            if isinstance(given, Bank | Comb) or (
                isinstance(given, Terminals) and type(given)._rated is None
            ):
                project.report(
                    "strip-item",
                    site(at.name, f"{at.lead}a group can't be called {name!r}"),
                    hint=f"give the group another name, because {name} is about the whole strip",
                )
                return None
        default, shade = self._default_part(project, part, color, part_at, color_at)
        read, failed = [], bool(unnamed)
        for name, (value, owner) in stated.items():
            place = place_of(name, owner)
            if not isinstance(value, Bank | Terminals | Comb):
                above = cls.__mro__ if owner is None else owner.__mro__[1:]
                inherited = any(issubclass(c, Strip) and name in c._stated for c in above)
                failed |= self._not_a_group(project, name, value, place, inherited)
                continue
            self._check_name(project, name, place)
            group = self._read_group(project, name, value, place, default, shade)
            if group is None:
                failed = True
            else:
                read.append(group)
        if failed:
            return None
        if default is not None and all(g.kind is Comb for g in read):
            project.report(
                "strip-item",
                site(part_at.item, f"{part_at.lead}{default.called} with no terminals"),
                hint=f"say how many there are, such as {part_at.write('T', 'Terminals(10)')}",
            )
        return read

    def _unnamed(self, project: RecordedProject, unnamed: Sequence[object], at: Where) -> None:
        """Report the values that a call gives with no keyword, such as a list of groups.

        One finding at the first of them says how to write them all.
        """
        values = [v for one in unnamed for v in (one if isinstance(one, list | tuple) else [one])]
        call = f'{type(self).__name__}("{self.tag}", '
        groups = _keywords([v for v in values if isinstance(v, _Group)])
        first = values[0] if values else unnamed[0]
        label = f"{_shown(first)} is not a group of terminals"
        hint = f"write each group as a keyword, such as {call}P=Bank(6), T=Terminals(10))"
        if isinstance(first, type) and issubclass(first, Terminals):
            label, hint = f"{_shown(first)} with no keyword", f"write part={_shown(first)}"
        elif groups:
            label = "a group with no name"
            hint = (
                "write each group as a keyword, whose name says what the group is for: "
                f"{call}{', '.join(groups)})"
            )
        project.report("strip-item", site(at, label), hint=hint)

    def _default_part(
        self,
        project: RecordedProject,
        part: object,
        color: object,
        part_at: GroupPlace,
        color_at: GroupPlace,
    ) -> tuple[_Rated | None, str | None]:
        """Return the part and the color that the strip states for its groups, or None for each.

        *part* and *color* are what the call states, or None. *part_at* and
        *color_at* are where the drawing states each, in the call or a class.
        """
        cls = type(self)
        shade = cls.color if color is None else color
        if isinstance(cls.part, str):
            if part is None and shade is None:
                return None, None
            word, at = ("part", part_at) if part is not None else ("color", color_at)
            project.report(
                "strip-item",
                site(
                    at.item,
                    f"{at.lead}{_declarer(cls, 'part')[0].__name__} is one part that you buy whole",
                ),
                hint=f"remove {word}, because it is about the terminal blocks of a strip that you "
                "build from blocks",
            )
            return None, None
        given = cls.part if part is None else part
        if given is None:
            if shade is not None:
                project.report(
                    "strip-color",
                    site(color_at.item, f"{color_at.lead}a color, and the strip states no part"),
                    hint=f"state the part too, such as {color_at.write('part', _BLOCK)}, or write "
                    f"the color on a part: P=Bank({_BLOCK}(6, {_shown(shade)}))",
                )
            return None, None
        if not (isinstance(given, type) and issubclass(given, Terminals) and given._rated):
            label, hint = self._no_part(given, part_at)
            project.report("strip-item", site(part_at.item, f"{part_at.lead}{label}"), hint=hint)
            return None, None
        default = _Rated(given.__name__, given._rated)
        self._check_kind(project, default, part_at.item, part_at.lead)
        wrong = _Reporter(project, color_at)
        return default, self._color_of(wrong, shade, default, color_at.item)

    def _no_part(self, given: object, at: GroupPlace) -> tuple[str, str]:
        """Return the label and the hint for *given*, a `part` that is no part class of terminals."""
        if isinstance(given, Terminals):
            named = type(given).__name__
            return (
                f"{_shown(given)} is not a part class of terminals",
                f"write the class with no count: {at.write('part', named)}",
            )
        if isinstance(given, str):
            named = _part_called(given) or _BLOCK
            return (
                f"{_shown(given)} is text, not a part class of terminals",
                f"write the part class of the blocks, with no quotes: {at.write('part', named)}",
            )
        if given is Terminals:
            return (
                "Terminals states no part number",
                "write a part class, which is a subclass of Terminals that states its part "
                f"number: {at.write('part', _BLOCK)}",
            )
        if isinstance(given, type) and issubclass(given, Terminals):
            self._partless.add(given)
            return (
                f"{given.__name__} states no part number",
                'write it in the class, such as part = "X-1"',
            )
        return (
            f"{_shown(given)} is not a part class of terminals",
            f"write the part class of the blocks, such as {at.write('part', _BLOCK)}",
        )

    def _check_name(self, project: RecordedProject, name: str, place: GroupPlace) -> None:
        """Report a group whose name `TB2.P` could not read.

        The group stays, so that a row that names one of its terminals by
        number adds no second finding.
        """
        hint = "give the group a short Python name, such as P=Bank(6) or V24=Terminals(1)"
        if name in _VERBS:
            hint = f"give the group another name, because .{name}() is a verb of the language"
        elif name in ("nc", "no"):
            hint = (
                "give the group another name, because a row writes .nc for a normally closed "
                "contact, and nothing for a normally open one"
            )
        elif _bank_name(name):
            if not hasattr(type(self), name) and name not in vars(self):
                return
            strip = self._called if place.in_class else self.tag
            hint = f"give the group another name, because .{name} means something else on {strip}"
        project.report(
            "strip-item",
            site(place.name, f"a group can't be called {name!r}"),
            hint=hint,
        )

    def _not_a_group(
        self,
        project: RecordedProject,
        name: str,
        value: object,
        place: GroupPlace,
        inherited: bool,
    ) -> bool:
        """Report *value*, which a strip writes under *name* and which is no group.

        It may be a misspelled `part` or `color`, a word that goes on a group, or
        a group with no kind, such as a bare number. *inherited* says that a class
        above writes a group of that name. Return True when the value stands for
        a group, so that the strip lacks one.
        """
        text = _shown(value)
        one, two = (place.write(name, f"{kind}({text})") for kind in ("Bank", "Terminals"))
        # `part` takes a class, and `color` a text.
        likely = "part" if isinstance(value, type) else "color" if isinstance(value, str) else ""
        stands = False
        at, label = place.name, f"a strip has no {name}="
        if likely and get_close_matches(name, [likely], 1):
            hint = f"write {place.write(likely, text)}"
        elif name in _GROUP_WORDS:
            label = f"{name}= goes on a group, not on the strip"
            hint = f"write it on the group that it is about: P=Bank(6, {name}={text})"
        elif name in _STRIP_WORDS:
            hint = f"state {name} in a part class, beside the part number"
        else:
            at, label, stands = place.item, f"{text} is not a group of terminals", True
            kinds = "for terminals that are jumpered together, or {} for separate ones"
            if isinstance(value, type) and issubclass(value, Terminals) and value._rated:
                label = f"{text} says neither how many terminals, nor whether they are joined"
                one, two = (place.write(name, f"{k}({text}(10))") for k in ("Bank", "Terminals"))
                hint = f"write {one} {kinds.format(two)}"
            elif type(value) is int or is_marking_list(value):
                hint = f"write {one} {kinds.format(two)}"
            elif value is None and inherited:
                label = f"{name} is a group of the class, and None does not remove it"
                hint = f"take {name} out of the class, and write it in each strip that has it"
            else:
                one, two, three = (
                    place.write(name, kind) for kind in ("Bank(6)", "Terminals(10)", "Comb()")
                )
                hint = f"write a group, such as {one}, {two} or {three}"
            if place.in_class and not inherited:
                hint += f". Start the name of a value that is no group with an underscore: _{name}"
        project.report("strip-item", site(at, f"{place.lead}{label}"), hint=hint)
        return stands

    def _read_group(
        self,
        project: RecordedProject,
        name: str,
        value: Bank | Terminals | Comb,
        place: GroupPlace,
        default: _Rated | None,
        color: str | None,
    ) -> _Read | None:
        """Return the group *value*, called *name*, after reporting each mistake in it.

        *default* and *color* are the part and the color that the strip
        states. They hold for a group that names no part. Return None for a
        part that is no group.
        """
        wrong = _Reporter(project, place)
        if isinstance(value, Comb):
            self._check_call(wrong, name, value, place.words)
            return _Read(name, Comb, wrong, self._level_of(wrong, value.level, None, place))
        if isinstance(value, Terminals) and value._rated is not None:
            # It could be a bank whose Bank() was left out, so it is never read as separate
            # terminals in silence.
            text = _shown(value) if value.size is not None else f"{type(value).__name__}(10)"
            wrong(
                f"{type(value).__name__}(...) names a part, not whether its terminals are joined",
                f"write {place.write(name, f'Bank({text})')} for terminals that are jumpered "
                f"together, or {place.write(name, f'Terminals({text})')} for separate ones",
            )
            return None
        kind: type[Bank | Terminals] = Bank if isinstance(value, Bank) else Terminals
        outer = kind.__name__
        example = place.write(name, "Bank(6)" if kind is Bank else "Terminals(10)")
        size = self._check_call(wrong, name, value, place.words)
        if isinstance(size, type) and issubclass(size, Terminals) and size._rated:
            if not wrong.used:
                wrong(
                    f"{size.__name__} with no count",
                    f"write how many: {place.write(name, f'{outer}({size.__name__}(10))')}",
                    place.inner,
                )
            default, size = _Rated(size.__name__, size._rated), 0
        elif isinstance(size, Terminals):
            inner = size
            if inner._rated is None or not isinstance(type(self).part, str):
                self._check_inner(wrong, name, outer, inner, place)
            else:
                wrong(
                    f"{_declarer(type(self), 'part')[0].__name__} is one part that you buy whole",
                    "write how many terminals the group has, with no part: "
                    + place.write(name, f"{outer}({_shown(inner.size)})"),
                    place.inner,
                )
                color = None
            if inner._rated is not None and not isinstance(type(self).part, str):
                default = _Rated(type(inner).__name__, inner._rated)
                at = place.inner_called or place.inner or place.item
                self._check_kind(project, default, at, place.lead)
                color = self._color_of(wrong, inner.color, default, place.color)
            size = inner.size
            if size is None and not wrong.used and not place.inner_words.keys() & {0, "size"}:
                wrong(
                    f"{type(inner).__name__}() does not say how many terminals",
                    f"write how many: {place.write(name, f'{outer}({type(inner).__name__}(10))')}",
                    place.inner,
                )
        if type(value.stop_after) is not bool:
            wrong(
                f"stop_after={_shown(value.stop_after)} is not True or False",
                "write stop_after=True for an end stop after the group",
                place.words.get("stop_after"),
            )
        # A group with a wrong size has no terminals, but the rows can still name a bank.
        marks: int | Sequence[int | str] = 0
        if is_marking_list(size) or type(size) is int and size > 0:
            marks = size
        elif wrong.used:
            # The finding is about the size, or the size waits until that mistake is fixed.
            pass
        elif size is None and not place.words.keys() & {0, "size"}:
            wrong(
                f"{outer}() does not say how many terminals", f"write how many, such as {example}"
            )
        elif type(size) is int:
            wrong(
                f"{size} is not a number of terminals",
                f"write how many terminals the group has, such as {example}",
            )
        elif isinstance(size, _Group):
            fix = f"write {place.write(name, _shown(size))}"
            if isinstance(size, Terminals) and size._rated is not None:
                fix = f"write {place.write(name, f'{outer}({_shown(size)})')}"
            elif type(size) is not kind:
                many = _shown(getattr(size, "size", 6))
                fix = (
                    f"write {place.write(name, f'Bank({many})')} for terminals that are jumpered "
                    f"together, or {place.write(name, f'Terminals({many})')} for separate ones"
                )
            wrong(f"{_shown(size)} inside another call", fix)
        else:
            listing = "Bank([3, 3, 3])" if kind is Bank else 'Terminals([12, "GND"])'
            wrong(
                f"{shown(size)} is not a number of terminals or a list of them",
                f"write how many terminals the group has, such as {example}, "
                f"or list their markings: {place.write(name, listing)}",
            )
        wires = self._wires_of(project, value.wires, default, place)
        if wires is None:
            wrong(
                f"{shown(value.wires)} is not a number of wires",
                "write how many wires each terminal accepts, such as wires=4",
                place.words.get("wires"),
            )
        return _Read(
            name,
            kind,
            wrong,
            level=self._level_of(wrong, value.level, default, place),
            marks=marks,
            wires=wires,
            part=default.states if default is not None else None,
            color=color,
            stop_after=value.stop_after is True,
        )

    def _check_call(
        self, wrong: _Reporter, name: str, value: _Group, words: Mapping[int | str, Where]
    ) -> Any:
        """Return the size that the call *value* gives, after reporting what it may not give.

        *words* says where the drawing writes each argument. A name in the call,
        as in `Bank("P", 6)`, and a color on a group in place of its part each
        get a hint with the right form.
        """
        size = getattr(value, "size", None)
        rated = isinstance(value, Terminals) and value._rated is not None
        stray = list(value._stray)
        if isinstance(value, Terminals) and value.color is not None and not rated:
            stray.insert(0, ("color" if "color" in words else 1, value.color))
        if not stray:
            return size
        kind, write = type(value).__name__, wrong.place.write
        key, given = stray[0]
        at, text = words.get(key), _shown(given)
        if isinstance(value, Comb):
            wrong(
                f"{text} in a Comb()",
                f"write only its level, such as {write(name, 'Comb(level=2)')}",
                at,
            )
        elif key == 1 and isinstance(size, str) and not isinstance(given, str):
            if isinstance(given, type) and issubclass(given, Terminals):
                text += "(10)"
            wrong(
                f"{_shown(size)} in {kind}(...) is a name, and the group has the name {name}",
                f"write {write(name, f'{kind}({text})')}",
                words.get(0),
            )
            return given
        elif isinstance(given, str) and not rated and (key == 1 or _like(key, "color")):
            part, many = _BLOCK, size
            if isinstance(size, Terminals):
                part, many = type(size).__name__, size.size
            fix = write(name, f"{kind}({part}({_shown(many)}, {text}))")
            wrong(
                f"{text} is the color of a part, and {kind}(...) is no part",
                f"write the color on the part, such as {fix}, or write {write('color', text)} on "
                "the strip, beside its part",
                at,
            )
        elif isinstance(key, int):
            hint = f"write how many terminals, and the rest by name, such as {kind}(6, wires=4)"
            if rated:
                hint = f'write how many terminals and a color, such as {kind}(6, "red")'
            wrong(f"{text} is one value too many", hint, at)
        else:
            takes = ("color",) if rated else _GROUP_WORDS
            close = next((word for word in takes if _like(key, word)), None)
            hint = f"write {close}={text}" if close else f"remove {key}="
            wrong(f"{kind}(...) takes no {key}=", hint, at)
        return size

    def _level_of(
        self, wrong: _Reporter, level: object, rated: _Rated | None, place: GroupPlace
    ) -> int:
        """Return *level* as a level of the part *rated*, or report why it is none.

        A level past the part's is kept, so that a row that names a terminal on
        it adds no second finding.
        """
        at = place.words.get("level")
        bottom = "level 1 is the bottom, nearest the DIN rail"
        if type(level) is not int or level < 1:
            wrong(f"level={_shown(level)} is not a level", f"write a whole number; {bottom}", at)
            return 1
        has = None if rated is None else rated.states.levels
        if rated is not None and has is not None and level > has:
            hint = f"write a level from 1 to {has}; {bottom}"
            if has == 1:
                hint = "remove level=, or use a part with more levels"
            plural = "level" if has == 1 else "levels"
            wrong(f"level={level}, but {rated.called} has {has} {plural}", hint, at)
        return level

    def _color_of(
        self, wrong: _Reporter, color: object, rated: _Rated, at: Where | None
    ) -> str | None:
        """Return *color* when the part *rated* comes in it, or None after a finding at *at*."""
        if color is None:
            return None
        if isinstance(color, str) and color in rated.states.comes_in:
            return color
        hint = f"write one of its colors: {', '.join(map(_token, rated.states.comes_in))}"
        if not rated.states.colors:
            hint = (
                f"leave the color out for a {PLAIN_COLOR} block, or add the color and its order "
                f"number to a colors table in {rated.called}, from the part's sheet"
            )
        wrong(f"{rated.called} does not come in {_shown(color)}", hint, at, code="strip-color")
        return None

    def _lay_out(self, project: RecordedProject, read: Sequence[_Read]) -> dict[str, Terminal]:
        """Return a part for each bank and each separate terminal of the groups *read*.

        Each level counts its positions from 1. A bank's part has the bank's
        name. Terminal 9's part is "[9]", and the part of a terminal marked
        GND is "GND". On a strip with levels, a counted terminal is marked with
        its position and its level, such as 5.3.
        """
        clash = (
            "give each terminal and bank its own marking. A marking may repeat only inside one "
            "bank, and counted terminals are numbered by place on the strip"
        )
        # A part with levels marks its terminals by level, even when only its level 1 is used.
        leveled = any(g.level > 1 or (g.part and (g.part.levels or 1) > 1) for g in read)
        parts: dict[str, Terminal] = {}
        placed = _placed(read)
        stops = {0, *(spots.stop - 1 for g, spots in placed if g.stop_after)}
        # The group whose list writes each marking. A clash with a counted terminal is its mistake.
        lists = {str(m): g for g in read if not isinstance(g.marks, int) for m in g.marks}
        for g, spots in placed:
            wrong = g.wrong
            if g.kind is Comb:
                self._comb_names.add(g.name)
                self._join(read, g)
                continue
            marks: Sequence[int | str] = spots
            if not isinstance(g.marks, int):
                marks = g.marks
            elif leveled:
                marks = [f"{spot}.{g.level}" for spot in spots]
            # A marking that repeats has one warning for its colon.
            for mark in dict.fromkeys(m for m in marks if isinstance(m, str)):
                place = wrong.place
                self._colon_mark(project, mark, place.item if place.in_class else None)
            if leveled:
                for spot, mark in zip(spots, marks, strict=True):
                    self._blocks.setdefault(spot, {})[g.level] = mark
            if g.kind is Terminals:
                keys = self._loose[g.name] = []
                self._by_place &= list(marks) == list(spots)
                for at, mark in enumerate(marks):
                    again = str(mark) in map(str, marks[:at])
                    blamed = lists.get(str(mark), g).wrong
                    key = self._mark(mark, blamed, "remove one of them" if again else clash)
                    # A marking that another terminal has is a finding, and the name still works.
                    # A marking that is not text or a number is a finding too, and names nothing.
                    known = self._keys.get(mark) if isinstance(mark, int | str) else None
                    if g.size == 1 and (named := key or known):
                        self._single[g.name] = named
                    if key is None:
                        continue
                    keys.append(key)
                    parts[key] = Terminal(Pin(key, label=str(mark)))
                    self._seats[key] = Seat(spots[at], g.level, g.color)
                    if not leveled:
                        self._places[spots[at]] = key
                    if g.wires is not None:
                        self._wires[key] = g.wires
                    if g.part is not None:
                        self._terminal_parts[key] = g.part
                continue
            if not leveled:
                self._banked |= dict.fromkeys(spots, g.name)
                self._bank_marks |= dict(zip(spots, marks, strict=True))
            if self._add(g.name, g.name, wrong, clash) is None:
                continue
            parts[g.name] = Terminal(g.name, bank=True)
            if not marks:
                continue
            # 3 and "3" print the same, so they are one marking.
            first: dict[str, int | str] = {}
            # A wrong marking that repeats has one finding.
            for mark in {(type(m), str(m)): m for m in marks}.values():
                if _is_marking(mark, wrong):
                    first.setdefault(str(mark), mark)
            # A terminal with a wrong marking still counts, so that its bank is not too small.
            own = tuple(first.get(str(mark), one_line(mark)) for mark in marks)
            limit = g.wires if g.wires is not None else math.inf
            seat = Seat(spots[0], g.level, g.color)
            self._banks.append(BankRec(g.name, own, limit, g.part, seat, wrong.place.name))
        _check_blocks(placed)
        _check_levels(project, read)
        banked = {name for name, part in parts.items() if part.bank}
        wrongs = {g.name: g.wrong for g in read}
        inside = self._check_banks(banked, wrongs, lists, clash)
        for name, key in self._single.items():
            # The name after a dot would mean the group's terminal and another one.
            others = [g for g, parts_ in self._loose.items() if name in parts_]
            others += [
                str(inside[k].in_bank) for k in (name, *self._alike.get(name, ())) if k in inside
            ]
            # A marking with a mistake has its own finding, and fixing it may free the name.
            if others and name != key and not any(wrongs[group].used for group in (name, *others)):
                wrongs[name](
                    f"the group {name} and another terminal would both be {py_name(self._named)}.{name}",
                    f"give the group {name} another name, or mark the terminal with something else",
                    wrongs[name].place.name,
                )
        # A bank that has a mistake of its own is not in the list, and its comb joins nothing.
        banks = {bank.name for bank in self._banks}
        self._combs = [pair for pair in self._combs if set(pair) <= banks]
        blocks = max((spots.stop - 1 for _, spots in placed), default=0)
        if blocks and not self._is_part:
            self._stops = tuple(sorted({*stops, blocks}))
        # The terminals of a bank come just before its bar.
        laid: dict[str, Terminal] = {}
        for name, part in parts.items():
            laid |= {key: one for key, one in inside.items() if one.in_bank == name}
            laid[name] = part
        return laid

    def _join(self, read: Sequence[_Read], comb: _Read) -> None:
        """Record the two banks that *comb* joins, which are the ones beside it on its level.

        A group with a mistake may belong there, so the comb then gets no finding.
        """
        level = [g for g in read if g.level == comb.level]
        at = level.index(comb)
        beside = [*level[max(at - 1, 0) : at], *level[at + 1 : at + 2]]
        names = [g.name for g in beside if g.kind is Bank]
        if len(names) == 2:
            self._combs.append((names[0], names[1]))
            return
        if any(g.wrong.used for g in read):
            return
        which = "" if len(level) == len(read) else f" on level {comb.level}"
        comb.wrong(
            f"a Comb() with no bank on one side{which}",
            "put it between two Bank() groups of one level",
        )

    def _wires_of(
        self,
        project: RecordedProject,
        declared: object,
        rated: _Rated | None,
        place: GroupPlace,
    ) -> int | None:
        """Return how many wires each terminal of a group accepts, or None for a wrong `wires=`.

        *declared* is what the group writes in `wires=`, or None. The group's
        value replaces the rating of the part, and the build warns
        `rating-differs` when the two differ, as it does for a device.
        With neither, a terminal accepts two. *place* is
        where the drawing writes the group, for the caret.
        """
        states = None if rated is None else rated.states.wires
        if declared is None:
            return WIRES if states is None else states
        if type(declared) is not int or declared < 1:
            return None
        if rated is not None and states is not None and declared != states:
            name = rated.called
            label = f"{place.lead}wires={declared}, but {name} states {states}"
            frames = [site(place.words.get("wires", place.item), label)]
            if rated.states.wires_at is not None:
                frames.append(site(rated.states.wires_at, f"{name} states {states}"))
            project.report(
                "rating-differs",
                *frames,
                hint=f"the build reads the drawing's value; remove wires= to use the value of "
                f"{name}, or correct {name} if the part's sheet gives the drawing's value",
                level="warning",
            )
        return declared

    def _check_inner(
        self, wrong: _Reporter, name: str, outer: str, inner: Terminals, place: GroupPlace
    ) -> None:
        """Report what the part inside a group may not say: a word of the group, or no part.

        A group holds another call only to give its terminals a part, so
        `Bank(Terminals(4))` is `Bank(4)` written another way. `wires=`,
        `level=` and `stop_after=` go on the group, so each has one place.
        *outer* is the kind of the group *name*, such as "Bank".
        """
        part = type(inner).__name__
        if inner._rated is not None:
            self._check_call(wrong, name, inner, place.inner_words)
        stated = {
            "wires": inner.wires is not None,
            "level": inner.level != 1,
            "stop_after": inner.stop_after is not False,
        }
        for word in (word for word, is_stated in stated.items() if is_stated):
            written = f"{word}={_shown(getattr(inner, word))}"
            wrong(
                f"{written} on the part inside the group",
                f"write it on the {outer}: {place.write(name, f'{outer}({part}(...), {written})')}",
                place.inner_words.get(word, place.inner),
            )
        if type(inner)._rated is None and type(inner) not in self._partless:
            wrong(
                f"{part}(...) inside a {outer} states no part",
                f"write {place.write(name, f'{outer}({_shown(inner.size)})')}, or put a part "
                f"class of terminals inside the {outer}",
                place.inner_called or place.inner,
            )

    def _check_kind(self, project: RecordedProject, rated: _Rated, at: Where, lead: str) -> None:
        """Warn when the part of a group is a fuse or a disconnect, which the build draws as plain.

        A plain terminal is one point. A fuse or a disconnect sits between its
        two sides, and the build does not model that yet. *at*
        is where the drawing writes the part. *lead* starts the label, as
        `GroupPlace.lead` says.
        """
        kind = rated.states.kind
        if kind not in ("fuse", "disconnect"):
            return
        label = f"{lead}{rated.called} is a {kind} terminal, and the build treats it as a plain one"
        device = "Fuse" if kind == "fuse" else "Disconnect"
        project.report(
            "strip-kind",
            site(at, label),
            hint=f"{kind} terminals are not built yet: draw the {kind} as a device, "
            f"such as {device}(...), and land its wires on plain terminals",
            level="warning",
        )

    def _check_banks(
        self,
        named: set[str],
        wrongs: Mapping[str, _Reporter],
        lists: Mapping[str, _Read],
        clash: str,
    ) -> dict[str, Terminal]:
        """Return a part for each terminal of a bank, and report each marking used elsewhere.

        *named* holds the names of the banks. *wrongs* reports a mistake in
        the group of each name, and *lists* holds the group whose list writes
        each marking. *clash* is the hint when two terminals have the marking.
        Terminals of a bank with one marking get one part, because no row can
        tell them apart. A marking that something else uses gets none.
        """
        # `_keys` holds the names of the banks too.
        parts = {key: marking for marking, key in self._keys.items() if marking not in named}
        separate = {str(marking) for marking in parts.values()}
        # 3 and "3" print the same, so they are one marking.
        banks = [(bank, {str(mark): mark for mark in bank.marks}) for bank in self._banks]
        dots = Counter(self._key(mark) for _, marks in banks for mark in marks.values())
        used: set[str] = set()
        made: dict[str, Terminal] = {}
        for bank, marks in banks:
            wrong = wrongs[bank.name]
            for text, mark in marks.items():
                key = self._key(mark)
                if text in named - {bank.name}:
                    wrong(
                        f"a terminal and a bank are both called {text}",
                        f"give the bank {text} another name, or mark the terminal with something else",
                    )
                elif text in separate or text in used:
                    blamed = lists[text].wrong if text in lists else wrong
                    blamed(f"two terminals are marked {text}", clash)
                elif key in parts:
                    both = part_name(self._named, key)
                    wrong(f"{parts[key]} and {text} would both be {both}", "change one marking")
                else:
                    if dots[key] > 1 or key in named:
                        # The name after a dot is the bank's, or two markings would share it.
                        bracket = _bracket(mark)
                        if dots[key] > 1:
                            self._alike.setdefault(key, []).append(bracket)
                        key = bracket
                    self._marks[mark] = key
                    made[key] = Terminal(Pin(key, label=text), in_bank=bank.name)
            used |= marks.keys()
        return made

    def _key_of(self, marking: int | str) -> str:
        if isinstance(marking, int) and self._names_place(marking):
            if marking in self._bank_marks:
                return self._marks.get(self._bank_marks[marking], "")
            return self._places.get(marking, "")
        if isinstance(marking, str) and marking in self._dots:
            # A card's label is named after a dot, so brackets do not name it.
            return marking
        return self._marks.get(marking) or super()._key_of(marking)

    def _find(self, key: str) -> Ref | None:
        key = self._dots.get(key, key)
        single = self._single.get(key)
        if single in self._rec.parts and (single == key or key not in self._rec.parts):
            return GroupTerminalRef(self, single, key)
        return super()._find(key)

    def _from_dots(self, text: str) -> Ref | tuple[Ref, ...] | None:
        """Return the bank that `TB["6.."]` starts in, or the terminals of `X1["6.3..8.3"]`.

        Return None for any other text with two ends. Any other text with an
        open end is an error.
        """
        if self._blocks and (run := _LEVEL_RUN.match(text)):
            low, level, high, other = run.groups()
            if level == other:
                return self._span(text, int(low), int(high), f".{level}")
            label = f'"{text}" goes from level {level} to level {other}'
            hint = "write the same level at both ends, or name each terminal in parentheses"
            raise UnknownName("unknown-part", where(), label, hint)
        name = text.strip(".")
        if ".." in name:
            return None
        # A number in quotes is the number that the brackets name without the dots.
        key = (name.isdecimal() and self._key_of(int(name))) or self._key_of(name)
        key = self._dots.get(key, key)
        part = self._rec.parts.get(key)
        if not isinstance(part, Terminal) or part.bank:
            marks = self._blocks.get(int(name), {}) if name.isdecimal() else {}
            banked = {mark for bank in self._banks for mark in bank.marks}
            if levels := [mark for _, mark in sorted(marks.items()) if mark in banked]:
                label = f"{self.tag} has {count(len(marks), 'terminal')} at position {name}"
                codes = [Code(self._rec.code, _bracket(f"{mark}..")) for mark in levels]
                hint = Hint("start on one level: ", spread(codes, " or "))
                raise UnknownName("unknown-part", where(), label, hint)
            # The first and the last terminal of each bank.
            ends = [
                [
                    Code(self._rec.code, _bracket(f"{self._as_written(m)}.."))
                    for m in dict.fromkeys(b)
                ]
                for b in ((bank.marks[0], bank.marks[-1]) for bank in self._banks)
            ]
            runs = spread([spread(codes, " to ") for codes in ends])
            hint = Hint("start at a terminal of a bank: ", runs) if ends else self._use()
            self._unknown(_bracket(text), where(), hint)
        code = self._part_code(key)
        if part.in_bank is None:
            label = f"{self._written(key)} is in no bank, and only a bank has a next terminal"
            raise UnknownName("unknown-part", where(), label, Hint("write ", code))
        if text != f"{name}..":
            right = Code(self._rec.code, _bracket(f"{name}.."))
            self._unknown(_bracket(text), where(), Hint("write ", right, " to start at ", code))
        return StartRef(self, part.in_bank, part.pins[0].text, text)

    def _found(self) -> dict[str, str]:
        dots = {name: name for name in self._dots}
        marks = {str(m): key for m, key in self._marks.items()}
        singles = {name: name for name in self._single}
        return super()._found() | singles | marks | dots

    def _row_code(self, key: str) -> Code:
        """Return how a row names the part *key*, in the code of a hint.

        It is `ZL1.X3` for a card's label, `TB5.V24` for the one terminal of
        the group V24, and `ZL1[14]` for any other terminal.
        """
        names = [name for name, part in self._dots.items() if part == key]
        names += [name for name, part in self._single.items() if part == key]
        if not names:
            return self._part_code(key)
        return Code(Named((self._rec, key), Code(self._rec.code, dotted(names[0]))))

    def _spot(self, key: str) -> str:
        """Return how brackets name the part *key*: on a strip part, by its place.

        A strip part with its own groups marks its terminal 5 as 105, say. Its
        part is "[105]", but `TB[105]` names place 105, so this returns `[5]`.
        """
        place = self._place_of(key)
        return dotted(key) if place is None else f"[{place}]"

    def _place_of(self, key: str) -> int | None:
        """Return the place that a number names as the terminal *key* on a strip part, or None.

        A number names a place on a strip part, in brackets and in `.spare()`
        alike. Anywhere else, or for a bank as a whole, this returns None.
        """
        if not self._names_places:
            return None
        places = sorted(self._places.keys() | self._bank_marks.keys())
        return next((place for place in places if self._key_of(place) == key), None)

    def _wrong_name(self, name: str) -> NoReturn:
        if name in self._alike:
            keys = self._alike[name]
            marks = [self._rec.parts[key].pins[0].text for key in keys]
            listed = " and ".join([", ".join(marks[:-1]), marks[-1]])
            every = "both" if len(keys) == 2 else "all"
            raise UnknownName(
                "unknown-part",
                where(),
                f"{listed} would {every} be {py_name(self.tag)}.{name}",
                Hint("write ", spread([self._part_code(key) for key in keys], " or ")),
            )
        if _faces(type(self)) and self._places and not self._own_groups and not self._labeled:
            # The card's labels come with the mount that joins the strip to the card.
            first, last = sorted(self._places)[0], sorted(self._places)[-1]
            self._unknown(
                f".{name}",
                where(),
                Hint(
                    f"mount the cable and its card on {py_name(self.tag)} before this row, so that "
                    "its terminals take the card's labels, or name the terminal by its place, ",
                    Code(self._rec.code, f"[{first}]"),
                    " to ",
                    Code(self._rec.code, f"[{last}]"),
                ),
            )
        self._no_terminal(name, f".{name}")
        super()._wrong_name(name)

    def _wrong(self, item: object) -> NoReturn:
        if isinstance(item, str):
            self._no_terminal(item, _bracket(item))
        items: tuple[Any, ...] = item if isinstance(item, tuple) else (item,)
        if items and all(self._levels_at(one) for one in items):
            spot = items[0]
            each = " for each position" if len(items) > 1 else ""
            raise UnknownName(
                "unknown-part",
                where(),
                f"{self.tag} has {count(len(self._blocks[spot]), 'terminal')} at position {spot}",
                Hint(f"write one level{each}: ", spread(self._levels_at(spot))),
            )
        super()._wrong(item)

    def _no_terminal(self, name: str, written: str) -> None:
        """Raise the error for the name of a group of separate terminals, or of a comb.

        *written* is how the row writes it, such as ".T". Do nothing for any
        other name.
        """
        if name not in self._loose and name not in self._comb_names:
            return
        keys = self._loose.get(name, [])
        kind = "a comb" if name in self._comb_names else "a group of separate terminals"
        hint = Hint("name one of them: ", self._run(keys)) if keys else self._use()
        if name in self._single:
            kind = "the name of a group"
            hint = Hint("write ", Code(self._rec.code, f".{name}"))
        label = f"{py_name(self.tag)}{written} is {kind}"
        raise UnknownName("unknown-part", where(), label, hint)

    def _levels_at(self, position: object) -> list[Code]:
        """Return how a row names each terminal of the block at *position*, or an empty list.

        Only a strip with levels has several there: `X1["5.1"], X1["5.2"]`.
        """
        marks = self._blocks.get(position, {}) if type(position) is int else {}
        return [self._part_code(self._key_of(mark)) for _, mark in sorted(marks.items())]

    def _run(self, keys: Sequence[str]) -> Hint:
        """Return *keys*, the terminals of one group in order, as a hint names them."""
        ends = [self._part_code(key) for key in dict.fromkeys((keys[0], keys[-1]))]
        return spread(ends, " to ")

    def mount(self, *devices: Any, **faces: Any) -> Self:
        """Mount devices on a face of this strip, as `Device.mount` does: `ZL1.mount(...)`.

        Only a strip whose class declares a face takes a device.
        Mount the device before a row names a terminal of the strip, because the
        mount may mark the terminals with a card's labels.
        """
        mount_on(self, devices, faces)
        return self

    def spare(self, *markings: int | str, note: object = None) -> Self:
        """Mark terminals that have one side empty on purpose: `TB.spare(6, "6.3")`.

        Each marking names a separate terminal or one terminal of a bank, as
        the strip marks it. A row may start from a marked terminal
        that no row feeds, and end on one that no row starts from. The build
        never picks a marked terminal for a row. `TB.spare(TB.V24)` marks the
        terminal of a group that holds one. A mistake in a marking is a
        finding, and the call goes on to the next marking. A terminal is no
        conductor, so a *note* is a `spare-note` finding.
        """
        if spoiled(self):
            return self
        project = current()
        at = where()
        if project.note(note, at) is not None:
            project.report(
                "spare-note",
                site(at, "a terminal takes no note", "note="),
                hint=NOTE_HINT,
            )
        if not markings:
            listed = self._spare_marks()
            example = _token(self._as_written(listed[0])) if listed else "6"
            project.report(
                "pin-what",
                site(at, "names no terminal"),
                hint=Hint(
                    "write the marking of each terminal that has one side empty, such as ",
                    Code(self._rec.code, f".spare({example})"),
                ),
            )
        places = _arg_places(project, "spare", len(markings))
        for marking, place in zip(markings, places, strict=True):
            spare = self._spare(project, marking, place or at)
            if spare is not None:
                self._spares.setdefault(spare.part, spare)
        return self

    def _spare(self, project: RecordedProject, marking: object, at: Where) -> Spare | None:
        """Return the terminal that `.spare()` names with *marking*, or None after a finding."""
        token = marking.text if isinstance(marking, TerminalRef) else _token(marking)

        def wrong(code: str, label: str, hint: Words) -> None:
            project.report(code, site(at, label, token), hint=hint)

        if isinstance(marking, GroupTerminalRef) and marking.device is self and marking.part:
            # `TB.spare(TB.V24)`: the name of a group is no marking, so the call takes the terminal.
            return Spare(marking.part, self._written(marking.part), at, token)
        # `TB.spare(TB[2])` names the terminal itself, and the fix is its marking.
        if isinstance(marking, TerminalRef) and marking.device is self:
            named = self._keys | self._marks
            listed = [m for m in self._spare_marks() if named.get(m) == marking.part]
            if listed:
                written = _token(self._as_written(listed[0]))
                wrong("pin-what", "a terminal, not its marking", Hint("write ", Code(written)))
                return None
        if (
            isinstance(marking, bool)
            or not isinstance(marking, int | str)
            or not str(marking).strip()
        ):
            hint = 'write the marking as a number or a string, such as 6 or "GND"'
            if isinstance(marking, float):
                hint = 'write a marking that has a dot in quotes, such as "6.3"'
            wrong("pin-what", "can't name a terminal", hint)
            return None
        parts = self._rec.parts
        # On a strip part a number names a place, as in brackets, whether a bank holds it or not.
        place = self._names_place(marking)
        key = self._places.get(marking) if place else self._keys.get(marking)
        mark = self._bank_marks.get(marking) if place else marking
        if key is not None and key in self._rec.separate:
            return Spare(key, self._written(key), at, token)
        if mark is not None and mark in self._marks:
            key = self._marks[mark]
            part = self._rec.parts[key]
            assert isinstance(part, Terminal) and part.in_bank is not None
            bank = next(b for b in self._banks if b.name == part.in_bank)
            if bank.marks.count(mark) == 1:
                return Spare(key, self._written(key), at, token)
            wrong(
                "pin-what",
                f"{bank.marks.count(mark)} terminals of {part_name(self.tag, bank.name)} are "
                f"marked {part.pins[0].text}",
                "give the terminal that has one side empty a marking of its own",
            )
            return None
        if key is not None and key in parts:
            bank = next((b for b in self._banks if b.name == key), None)
            own = [m for m in bank.marks if bank.marks.count(m) == 1] if bank else []
            hint = "give one terminal of the bank a marking of its own"
            if own:
                hint = f"mark one terminal of the bank: {_runs(list(map(self._as_written, own)))}"
            wrong(
                "pin-what",
                f"{part_name(self.tag, key)} is a bank, and .spare() marks one terminal",
                hint,
            )
            return None
        listed = self._spare_marks()
        # A marking may be written in the wrong way, such as "6" for 6.
        alike = [m for m in listed if str(m) == str(marking)]
        hint: Words
        if alike:
            hint = Hint("write ", Code(_token(self._as_written(alike[0]))))
        elif type(marking) is int and marking in self._blocks:
            hint = f"write one level: {', '.join(map(_token, self._blocks[marking].values()))}"
        elif isinstance(marking, str) and marking in self._single:
            # Text is a marking, as in brackets, so the name of a group goes after a dot.
            hint = Hint("write ", Code(self._rec.code, f".{marking}"))
        elif isinstance(marking, str) and marking in self._loose:
            own = [m for m in listed if self._keys.get(m) in self._loose[marking]]
            hint = f"mark one terminal of the group: {_runs(list(map(self._as_written, own)))}"
        elif listed:
            hint = f"mark one of its terminals: {_runs(list(map(self._as_written, listed)))}"
        else:
            hint = self._use()
        missing = f"no place {token}" if place else f"no terminal marked {token}"
        wrong("unknown-part", f"{self.tag} has {missing}", hint)
        return None

    def _as_written(self, marking: int | str) -> int | str:
        """Return what `.spare()` reads as the terminal marked *marking*.

        On a strip part, a number names a place, not a marking. So when a
        card's labels mark terminal 14 as 3, a hint writes 14 for it, and
        never 3, which names terminal 3.
        """
        if not self._names_place(marking):
            return marking
        place = self._place_of(self._marks.get(marking) or self._keys.get(marking, ""))
        return marking if place is None else place

    def _spare_marks(self) -> list[int | str]:
        """Return the markings that `.spare()` accepts: the separate terminals, then the banks.

        A marking that several terminals of a bank share is not one of them.
        """
        found = [m for m, key in self._keys.items() if key in self._rec.separate]
        for bank in self._banks:
            found += [m for m in bank.marks if m in self._marks and bank.marks.count(m) == 1]
        return found

    def _method_hint(self) -> Hint:
        """Return the hint for `TB.spare`, the method, where a terminal goes."""
        key = self._key_of("spare")
        if self._find(key) is not None:
            return Hint("write ", self._part_code(key))
        return self._use()

    def _use(self, each: str = "") -> Hint:
        """Return what to write in place of a name that the strip does not have."""
        if not self._rec.parts:
            tag = json.dumps(self.tag, ensure_ascii=False)
            call = f" = {type(self).__name__}({tag}, T=Terminals(10))"
            return Hint("list its terminals: ", Code(self._rec.code, call))
        numbers = self._rec.separate
        runs: list[Words] = [*self._bank_codes()]
        # Brackets on a strip part name places, whatever the markings.
        if self._blocks:
            runs += [self._run(keys) for keys in self._loose.values() if keys]
        elif not self._by_place and not self._names_places:
            runs += [self._part_code(key) for key in numbers]
        elif numbers:
            # Several Terminals() groups can leave a gap that a bank fills.
            runs.append(self._run(numbers))
        return Hint(f"name one terminal or bank{each}: ", spread(runs))

    def _index_hint(self, ref: TerminalRef, index: object) -> Hint:
        """Return the hint for a bank with an index after it, such as `TB4.P[3]`.

        Brackets count the terminals across the strip, so when `TB4[3]` is a
        terminal of the bank, the hint names it.
        """
        key = ""
        if isinstance(index, int | str) and not isinstance(index, bool):
            key = self._key_of(index)
        part = self._rec.parts.get(key)
        if isinstance(part, Terminal) and ref.part is not None and part.in_bank == ref.part:
            return Hint(
                "write ",
                self._part_code(key),
                f" for terminal {index}, or ",
                ref.code,
                " for any terminal of the bank",
            )
        return super()._index_hint(ref, index)

    def _bank_codes(self) -> list[Code]:
        """Return each bank of the strip as a row names it, in the code of a hint: `TB.P`."""
        # A bank whose name a dot can't write has a finding of its own, and the hint skips it.
        return [
            self._part_code(bank.name)
            for bank in self._banks
            if _bank_name(bank.name) and not hasattr(type(self), bank.name)
        ]

    def _whole_hint(
        self, named: set[str], tied: set[str], near: str | None = None, lines: int = 1
    ) -> Hint:
        """Return the hint for a row that names the whole strip: its banks and free terminals.

        *named* holds the parts that rows name, and *tied* those that `.mount()`
        ties to the pin of a plug, such as a card's pin. A free terminal is a
        separate terminal that is in neither set and that `.spare()` does not
        mark. *near* is the tied terminal on an end of the row, which the row
        means. *lines* is how many lines the row has, so that the hint names a
        place for each. The hint writes each place as a row names it, so that
        you can paste it.
        """
        if not self._rec.parts:
            return self._use()
        name = py_name(self.tag)
        goes = "the row goes" if lines == 1 else "each line goes"
        tied_hint = (
            f"mounting ties each terminal of {name} to a pin of the device plugged into it, so "
            f"name the terminal of the pin that {goes} to"
        )
        other = ", or land the row on another strip"
        if near is not None:
            return Hint(tied_hint, ", ", self._row_code(near), other)
        banks = self._bank_codes()
        free = [
            self._row_code(key)
            for key in self._rec.separate
            if key not in named and key not in tied and key not in self._spares
        ]
        if lines > 1:
            places = [*free, *banks][:lines]
            if len(places) < lines and tied:
                return Hint(tied_hint, other)
            if len(places) < lines:
                return Hint(
                    f"the row has {lines} lines, and {name} has {count(len(places), 'free place')}"
                    f", so add a group of Terminals(...) to {name}"
                )
            pasted = Code("(", code_list(places), ")")
            return Hint(f"the row has {lines} lines, so name a place for each: ", pasted)
        # A long strip would make a long hint, so it lists the first few free terminals.
        more = f". {name} has {count(len(free), 'free terminal')}" if len(free) > _LISTED else ""
        names = [*banks, *free[:_LISTED]]
        if not names and tied:
            return Hint(tied_hint, other)
        if not names:
            return Hint(
                f"add a group of Terminals(...) to {name}, because rows name all its terminals"
            )
        kinds = " or ".join(
            kind for kind, some in (("a bank", banks), ("a free terminal", free)) if some
        )
        return Hint(f"name {kinds}: ", spread(names), more)

    def __repr__(self) -> str:
        """The strip as a declaration writes it, with its tag alone: `Strip("TB1")`."""
        tag = vars(self).get("tag")
        written = json.dumps(tag, ensure_ascii=False) if isinstance(tag, str) else ""
        return f"{type(self).__name__}({written})"

    def __str__(self) -> str:
        """The groups and the terminals of the strip, as `print()` shows them (`ferrule.printed`)."""
        from ferrule.printed import strip_text

        return strip_text(self)

    def __format__(self, spec: str) -> str:
        """The short form, so that `f"See {TB1}"` in a description or a note stays on one line."""
        return format(repr(self), spec)


def _check_class(project: RecordedProject, cls: type[Strip], at: Where) -> bool:
    """Report each mistake in the class of a strip that its groups alone don't show.

    Strips of one class repeat a finding, and the build keeps one.
    *at* is the strip's declaration, for a class whose source can't
    be found. Return False when the strip lacks a group for it.
    """
    classes = [c for c in cls.__mro__ if issubclass(c, Strip) and c is not Strip]
    readable = True
    for owner in classes:
        parents = [c.__name__ for c in _strip_parents(owner)]
        if len(parents) > 1:
            # Which groups come first, and which one of two with a name wins, would be a guess.
            named = f"{', '.join(parents[:-1])} and {parents[-1]}"
            project.report(
                "strip-item",
                site(
                    owner._class_at or at,
                    f"{owner.__name__} has {len(parents)} strip classes as parents: {named}",
                ),
                hint=f"write one class with all the groups: class {owner.__name__}(Strip)",
            )
            readable = False
    for owner in cls.__mro__:
        # The class statement takes out each group in a strip class. One that is left came later.
        # `_read_groups` reports a group called `part` or `color`.
        left = [n for n, value in vars(owner).items() if isinstance(value, _Group)]
        for name in [n for n in left if n not in ("part", "color")]:
            label = f"{owner.__name__} is no subclass of Strip, and it writes the group {name}"
            taker = next(c for c in reversed(classes) if issubclass(c, owner))
            hint = f"write {name} in the body of {taker.__name__}, which is a subclass of Strip"
            if issubclass(owner, Strip):
                label = f"{name} is set on {owner.__name__} after its class statement"
                hint = f"write {name} in the body of the class, or in the call"
            place = line_of(owner, name) or cls._class_at or at
            project.report("strip-item", site(place, label), hint=hint)
            # A row that names it reads this object, and adds no second finding.
            object.__setattr__(vars(owner)[name], "_dead", True)
            readable = False
    for owner in classes:
        for name, first, second in repeated(owner):
            if name in owner._stated:
                label, hint = f"group called {name}", "give each group of the class its own name"
            elif name in _STRIP_WORDS:
                label, hint = name, f"keep one {name}, because Python reads only the last one"
            else:
                continue
            frames = site(second, f"a second {label}"), site(first, "the first one")
            project.report("strip-item", *frames, hint=hint)
        _check_bought(project, owner)
    if len(classes) > 2 and all(len(_strip_parents(c)) < 2 for c in classes):
        chain = " < ".join(c.__name__ for c in reversed(classes))
        project.report(
            "strip-depth",
            site(cls._class_at or at, f"{chain} is three classes deep"),
            hint=f"make {cls.__name__} a subclass of Strip or of {classes[-1].__name__}, so that a "
            "reader finds all its groups in two places at most",
            level="warning",
        )
    return readable


def _check_bought(project: RecordedProject, owner: type[Strip]) -> None:
    """Warn when *owner* writes the number of a terminal block where its part class goes.

    Text in `part` says that the strip is one part that you buy whole. It is a
    likely mistake when a known part class of terminals has the number, or
    when the class has a bank and names no maker.
    """
    number_, at = vars(owner).get("part"), line_of(owner, "part")
    if not isinstance(number_, str) or at is None:
        return
    block = _part_called(number_)
    bank = any(isinstance(value, Bank) for value, _ in owner._stated.values())
    if block is None and (owner.maker is not None or not bank):
        return
    hint = f"for a strip of blocks, write the part class: part = {block or _BLOCK}"
    if block is None:
        hint += ". For a part that you buy whole, state its maker too"
    project.report(
        "strip-item",
        site(at, f"text here says that you buy {owner.__name__} whole, as one part"),
        hint=hint,
        level="warning",
    )


def _part_called(number_: str, base: type[Terminals] = Terminals) -> str | None:
    """Return the name of a part class of terminals whose part number is *number_*, or None."""
    for cls in base.__subclasses__():
        if cls.part == number_:
            return cls.__name__
        if found := _part_called(number_, cls):
            return found
    return None


def _placed(read: Sequence[_Read]) -> list[tuple[_Read, range]]:
    """Return each group with its positions. Each level counts its positions from 1."""
    used = Counter[int]()
    placed = []
    for g in read:
        placed.append((g, range(used[g.level] + 1, used[g.level] + g.size + 1)))
        used[g.level] += g.size
    return placed


def _check_blocks(placed: Sequence[tuple[_Read, range]]) -> None:
    """Report the first group on blocks that another level gives another part or color.

    The terminals at one position are levels of one block, so each level
    has the same part and the same color there.
    """
    blocks: dict[int, _Read] = {}
    for g, spots in placed:
        for spot in spots:
            other = blocks.setdefault(spot, g)
            if g.block == other.block or g.wrong.used or other.wrong.used:
                continue
            hint = (
                "the levels at one position are one block, so give the groups one part and one "
                "color, with part and color on the strip"
            )
            levels = {(x.part.levels or 1, x.name) for x in (g, other) if x.part is not None}
            if len({has for has, _ in levels}) == 2:
                hint = (
                    f"write {min(levels)[1]} after the groups of the blocks with more levels, "
                    "because each level counts its positions from 1"
                )
            g.wrong(f"block {spot} is {g.block} here, and {other.block} in {other.name}", hint)
            return


def _check_levels(project: RecordedProject, read: Sequence[_Read]) -> None:
    """Warn about a level over an empty one, on blocks that don't say how many levels they have."""
    levels = {g.level for g in read}
    for g in read:
        stated = g.part is not None and g.part.levels is not None
        if g.level == 1 or g.level - 1 in levels or stated or g.wrong.used:
            continue
        place = g.wrong.place
        label = f"{place.lead}level={g.level}, and no group is on level {g.level - 1}"
        project.report(
            "strip-item",
            site(place.words.get("level", place.item), label),
            hint="count the levels from 1 at the bottom, or state the part, whose class says how "
            "many levels the block has",
            level="warning",
        )


def _like(word: object, right: str) -> bool:
    """Say whether *word* is *right* or a misspelling of it."""
    return isinstance(word, str) and bool(get_close_matches(word, [right], 1))


def _keywords(groups: Sequence[_Group]) -> list[str]:
    """Return *groups*, which have no names, as a call writes them: `P=Bank(6)`.

    The name in `Bank("P", 6)` is its keyword.
    """
    used: set[str] = set()
    written = []
    for group in groups:
        size, text = getattr(group, "size", None), _shown(group)
        name = "P" if isinstance(group, Bank) else "J" if isinstance(group, Comb) else "T"
        if isinstance(size, str) and group._stray:
            name = size if _bank_name(size) else name
            text = f"{type(group).__name__}({_shown(group._stray[0][1])})"
        elif isinstance(group, Terminals) and group._rated is not None:
            text = f"Terminals({text})"
        numbered = (f"{name}{n}" for n in range(2, len(groups) + 2))
        name = name if name not in used else next(n for n in numbered if n not in used)
        used.add(name)
        written.append(f"{name}={text}")
    return written


def _shown(value: object) -> str:
    """Return *value* as a message writes it: `KN_T12`, `KN_T12(6, "red")`, `"red"` or `6`."""
    if isinstance(value, type):
        return value.__name__
    if isinstance(value, _Group):
        given = []
        for f in fields(cast(Any, value)):
            own = getattr(value, f.name)
            if own is not None and (not f.kw_only or own != f.default):
                given.append(f"{f.name}={_shown(own)}" if f.kw_only else _shown(own))
        return f"{type(value).__name__}({', '.join(given)})"
    return _token(value) if isinstance(value, str) else shown(value)


def _count(groups: Sequence[object]) -> int:
    """Return how many terminals *groups* hold. A group with a mistake in its size counts none."""
    sizes = [group.size for group in groups if isinstance(group, Bank | Terminals)]
    # A group of a part holds the call whose size counts: Bank(KN_T12(4)).
    sizes = [size.size if isinstance(size, Terminals) else size for size in sizes]
    return sum(
        len(size) if is_marking_list(size) else size if type(size) is int and size > 0 else 0
        for size in sizes
    )


def _by_bank(banked: dict[int, str]) -> dict[str, list[int]]:
    """Return the places of each bank in *banked*, which maps a place to its bank."""
    found: dict[str, list[int]] = {}
    for place, bank in sorted(banked.items()):
        found.setdefault(bank, []).append(place)
    return found


def _is_bought(cls: type[Strip]) -> bool:
    """Say whether the strip class *cls* is a part that you buy whole, such as a ZIPLink module."""
    return isinstance(cls.part, str) or bool(_faces(cls))


def _strip_parents(cls: type) -> list[type[Strip]]:
    """Return the strip classes that the class statement of *cls* names, leaving out `Strip`."""
    return [base for base in cls.__bases__ if issubclass(base, Strip) and base is not Strip]


def _faces(cls: type) -> dict[str, Attach]:
    """Return the faces that the strip class *cls* and its bases declare, by name."""
    found: dict[str, Attach] = {}
    for base in reversed(cls.__mro__):
        found |= {name: value for name, value in vars(base).items() if isinstance(value, Attach)}
    return found


def strip_method(item: object) -> tuple[str, Hint] | None:
    """Return the label and the hint for a method of a strip, such as `TB.spare`, in place of a terminal.

    It is None when *item* is not such a method.
    """
    if isinstance(item, MethodType) and isinstance(item.__self__, Strip):
        strip = item.__self__
        return f"{py_name(strip.tag)}.{item.__name__} is not a terminal", strip._method_hint()
    return None


def _bank_name(name: object) -> bool:
    return isinstance(name, str) and name.isidentifier() and not name.startswith("_")
