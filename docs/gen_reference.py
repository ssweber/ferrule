"""Write the pages of the API reference of the docs site to `docs_build/reference/`.

Each page lists names of ferrule, and mkdocstrings writes the text of each from its docstring when
the site is built. The public names are those in the `__all__` of a module of ferrule. `problems()`
compares them with `PAGES`, and the script stops when a public name has no page. The names of
`ferrule.hardware` are the exception. They are device types, and each has an entry in the device
pages. The script also stops when a docstring on a page names a file, a module or a function that
a reader of the site can't find.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import pkgutil
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import ferrule
from ferrule.device import Device
from ferrule.symbols import ANSI

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = "reference"
# Modules whose `__all__` is for ferrule itself. `ferrule.device` has the names of
# `ferrule.contacts` that a device type needs.
INTERNAL = {"ferrule.contacts"}
# The public attributes of `Device` that its page does not list. The text of `Device` itself
# describes the first three. A row writes the last two on a contact, and a device refuses them.
UNLISTED = {"part", "maker", "catalog", "nc", "no"}


def symbols_text() -> str:
    """Return the names that `symbol=` accepts, and which of them are drawn as a box."""
    boxes = sorted(name for name, entry in ANSI.items() if entry is ANSI["box"])
    others = sorted(ANSI.keys() - set(boxes))
    drawn, plain = (", ".join(f"`{name}`" for name in names) for names in (others, boxes))
    return f"The names are {drawn}.\n\nThese names draw a plain box: {plain}."


@dataclass(frozen=True)
class Page:
    """A page of the reference.

    `names` lists its names, from the module of `module`. `more` lists names of other modules, each
    with its module. `members` lists the methods and attributes of a class that its entry shows. The
    entry of any other class shows its call and its docstring only. `no_call` lists the names whose
    entry shows the docstring without the call. `shared` is a section about what several names have
    in common, and it stands before the entries.
    """

    slug: str
    title: str
    intro: str
    module: str
    names: tuple[str, ...]
    more: tuple[str, ...] = ()
    members: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    no_call: tuple[str, ...] = ()
    shared: str = ""

    @property
    def paths(self) -> tuple[str, ...]:
        """The full path of each name, such as "ferrule.parts.Load", in the order of the page."""
        return (*(f"{self.module}.{name}" for name in self.names), *self.more)

    def imports(self, public: set[str]) -> dict[str, list[str]]:
        """Return the names of the page that are in *public*, by the module that you import from."""
        found: dict[str, list[str]] = {}
        for path in self.paths:
            if path in public:
                module, _, name = path.rpartition(".")
                found.setdefault(module, []).append(name)
        return found


PAGES = (
    Page(
        "drawing",
        "The drawing file",
        """\
The names that a drawing file gets from `from ferrule import *`: the words of the rows, the pin
functions, and the declarations around the rows. [Core concepts](../../getting-started/concepts.md)
shows them in a drawing. No device type is among them, so you import each type by name.

`Return`, `Supply`, `Earth` and `Shield` are the pin functions. In a device type, `Return("A2")`
makes a pin that has the function. In a declaration, `.pin(Return, DC_0V)` connects every pin of the
device that has it.""",
        "ferrule",
        (
            *("Sheet", "power", "wire", "load", "sense", "feed", "comment", "Or", "And"),
            *("Return", "Supply", "Earth", "Shield"),
            *("Project", "Location", "Rail", "Strip", "Bank", "Terminals", "Comb", "Cable"),
            "tolerance_of",
        ),
        members={"Rail": ("supply", "earth"), "Strip": ("mount", "spare"), "Cable": ("spare",)},
        # These accept any arguments at run time, so that the strip can report a wrong one.
        # mkdocstrings would show a call with no arguments.
        no_call=("Bank", "Terminals", "Comb"),
    ),
    Page(
        "device",
        "Device types",
        """\
A device type is a subclass of `Device`. Its class attributes are its [parts and pins](parts.md).
[Your own devices](../../getting-started/concepts.md#your-own-devices) has a small one, and
[Common circuits](../../getting-started/circuits.md#a-controller-of-your-own-type) has one with
several parts. The other names on this page are for a type with options that change its parts.""",
        "ferrule.device",
        (
            *("Device", "PartOption", "ContactOption", "ContactList", "ContactsText", "Each"),
            "REQUIRED",
        ),
        ("ferrule.relays.RelayOption", "ferrule.positions.WordsText")
        + ("ferrule.positions.contacts_of",),
        members={
            "Device": (
                *("takes", "labels", "terminals", "links", "drawn_as"),
                *("north", "south", "east", "west"),
                *("moves", "contact_list", "word_lists", "channels"),
                *("parts_on_host", "positioned", "contactor", "soft_starter", "resistive"),
                *("mech_interlock", "groundable", "estop", "premade", "boxed", "pigtail"),
                *("define", "contact_parts", "option", "option_tap", "sides", "check"),
                *("pin", "spare", "mount"),
            )
        },
    ),
    Page(
        "parts",
        "Parts and pins",
        """\
What the body of a device type lists. A part is a group of pins with one job, and the job decides
which word of a row can name it: `load()` takes a `Load`, `sense()` an `Input`, `wire()` a
`Through` or a `Contact`, and `power()` a `Source`. [The drawing file](drawing.md) has the four pin
functions, such as `Return`.""",
        "ferrule.parts",
        (
            *("Load", "Transform", "Contact", "Through", "Resistance", "Capacitance"),
            *("Input", "Source", "Port", "Window", "Reference", "Pin"),
            *("Attach", "Connector", "Host", "Bus", "Jumper", "Joins", "Group", "Faces"),
            *("Main", "Decl"),
        ),
        shared=f"""\
## Arguments that several parts accept

**`default=True`** marks the part that a row means when it names only the device. A contactor marks
its coil for `load()` and its poles for `wire()`, so `load(pump_starter)` is the coil. Mark at most
one part for each word. A type with one part needs no mark. If a type has several parts and no mark,
a row must name the part, such as `load(fan.motor)`. One exception is a device whose declaration lists
one contact, because `wire()` then takes the device for that contact.

**`confirmed=False`** says that nobody has checked the pin names of the part against a drawing or
the maker's sheet. It is a note in the device type. The build doesn't report it.

**`guards=`** names what a contact must be in series with: a pin, a label or a part of the same
device. The trip contact of an overload relay has `guards="top:coil"`. That is the part `coil` of
the device mounted on the face `top`, the contactor. You get the warning `guard-not-in-series` when
the guarded part still has power after the contact trips.

**`symbol=`** names the drawing of the part, such as `symbol="valve"`. Without it, a `Load` is drawn
as a coil, a `Contact` as a plain contact, a `Window` as a current transformer, and any other part
as a box. You can't add a symbol of your own. {symbols_text()}""",
    ),
    Page(
        "ratings",
        "Ratings",
        """\
What a load draws and what a part is rated for, as you write it on a [part](parts.md):
`Load("A1", Return("A2"), draw=VA(sealed=7, inrush=70))`. A declaration in a drawing states the
same things with keywords, such as `watts=5`. The `takes` of the [type](device.md) says which
keywords it accepts.""",
        "ferrule.quantities",
        ("Watts", "VA", "Amps", "HP"),
    ),
    Page(
        "checks",
        "Checks of your own",
        """\
A device type can have a rule of its own. Write it as the static method `check(view)` of the type.
The build calls it for each device of the type, after it has worked out which pins are connected.
`view` is a `DeviceView` of the device. Return a list of findings, or an empty list.

```python
from ferrule import Return
from ferrule.device import Device
from ferrule.findings import Finding, finding, site
from ferrule.parts import Load
from ferrule.view import DeviceView

class PurgeFan(Device):
    motor = Load("L", Return("N"), symbol="box", default=True)
    alarm = Load("X1", Return("X2"), symbol="box")

    @staticmethod
    def check(view: DeviceView) -> list[Finding]:
        if view.powered("motor") and not view.powered("alarm"):
            return [
                finding(
                    "purge-alarm",
                    site(view.where, "the alarm of this fan has no power"),
                    hint="feed X1 and X2 from the circuit of the fan",
                    level="warning",
                )
            ]
        return []
```

`PointView`, `UseView`, `JumperView`, `Value` and `Where` are the types of what a view and a finding
hold. You read them and don't import them.""",
        "ferrule.view",
        ("DeviceView", "PartView"),
        (
            *("ferrule.view.PointView", "ferrule.view.UseView", "ferrule.view.JumperView"),
            *("ferrule.quantities.Value", "ferrule.findings.finding", "ferrule.findings.site"),
            *("ferrule.findings.Finding", "ferrule.findings.Where"),
            "ferrule.rules.check_interlock",
        ),
        members={
            "DeviceView": ("name", "hosts", "host", "mounted", "powered"),
            "Finding": ("where", "message"),
        },
        # The build makes each view, and the call shows private fields.
        no_call=("DeviceView",),
    ),
)


def public_names() -> set[str]:
    """Return the full path of each name that a module of ferrule lists in its `__all__`."""
    found = {f"ferrule.{name}" for name in ferrule.__all__}
    for module in pkgutil.iter_modules(ferrule.__path__, "ferrule."):
        # Importing `ferrule.__main__` runs the command. A package is `ferrule.hardware`, or it
        # holds steps of the build, which have no names for a user.
        if module.ispkg or module.name == "ferrule.__main__" or module.name in INTERNAL:
            continue
        names = getattr(importlib.import_module(module.name), "__all__", ())
        found |= {f"{module.name}.{name}" for name in names}
    return found


def problems(pages: tuple[Page, ...] = PAGES) -> list[str]:
    """Return a line for each public name with no page, and for each name in *pages* that is wrong."""
    listed = Counter(path for page in pages for path in page.paths)
    values = {}
    found = []
    for path in listed:
        module, _, name = path.rpartition(".")
        value = getattr(importlib.import_module(module), name, None)
        if value is None:
            found.append(f"{path} is on a page, and ferrule has no such name")
        values[path] = value
    twice = [path for path, count in listed.items() if count > 1]
    found += [f"{path} is on the pages more than once" for path in twice]
    # A module can list a name that another module defines, such as `ferrule.device.ContactList`.
    for path in sorted(public_names() - set(listed)):
        module, _, name = path.rpartition(".")
        value = getattr(importlib.import_module(module), name)
        if not any(value is other for other in values.values()):
            found.append(f"{path} is public, and it has no page")
    for page in pages:
        for owner, members in page.members.items():
            path = next((path for path in page.paths if path.endswith(f".{owner}")), None)
            if path is None:
                found.append(f"{page.slug} lists members of {owner}, which is not on that page")
                continue
            found += [
                f"{path} has no member {name}, and the page {page.slug} lists it"
                for name in members
                if not hasattr(values[path], name)
            ]
            if values[path] is Device:
                found += [
                    f"Device.{name} is public, and the page {page.slug} does not list it"
                    for name in sorted(device_members() - set(members) - UNLISTED)
                ]
    return found


def device_members() -> set[str]:
    """Return the name of each public fact and method of `Device`."""
    facts = {name for name, kind in Device.__annotations__.items() if "ClassVar" in str(kind)}
    methods = {name for name, _ in inspect.getmembers(Device, inspect.isroutine)}
    return {name for name in facts | methods if not name.startswith("_")}


def internal_names(text: str) -> list[str]:
    """Return each file, module and function that *text* names and that is on no page.

    A function counts when *text* calls it with nothing in the brackets, such as `define()`.
    """
    public = {path.rpartition(".")[0] for path in public_names()} | {"ferrule.hardware"}
    shown = {path.rpartition(".")[2] for page in PAGES for path in page.paths} | {"super"}
    shown |= {name for page in PAGES for names in page.members.values() for name in names}
    found = set(re.findall(r"\b\w+\.py\b", text))
    for name, call in re.findall(r"\b((?:\w+\.)*[a-z_]\w*)(\(\))?", text):
        module = ".".join(name.split(".")[:2])
        if module.startswith("ferrule.") and module not in public | {"ferrule.toml"}:
            found.add(name + call)
        # Every Python class has a method such as `__post_init__()`.
        elif call and not (last := name.rpartition(".")[2]).startswith("__") and last not in shown:
            found.add(name + call)
    return sorted(found)


def docstring_problems() -> list[str]:
    """Return a line for each name in a docstring on a page that `internal_names()` returns."""
    # Only the dependency group `docs` has griffe, with which mkdocstrings reads the docstrings.
    import griffe

    package = griffe.load("ferrule", search_paths=[ROOT / "src"])
    found = []
    for page in PAGES:
        for path in page.paths:
            entry = package[path.removeprefix("ferrule.")]
            entry = entry.final_target if entry.is_alias else entry
            members = page.members.get(path.rpartition(".")[2], ())
            for one in (entry, *(entry.all_members[name] for name in members)):
                if one.docstring is None:
                    found.append(f"{one.path} has no docstring")
                    continue
                at = f"{one.relative_filepath.as_posix()}:{one.docstring.lineno}"
                found += [
                    f"{at}: the docstring of {one.path} names {name}, which is not on the site"
                    for name in internal_names(one.docstring.value)
                ]
    return found


def page_text(page: Page, public: set[str]) -> str:
    """Return the text of *page*, with a directive for mkdocstrings for each name.

    *public* is what `public_names()` returns.
    """
    lines = [f"# {page.title}", "", page.intro, "", "| Import from | Names |", "| --- | --- |"]
    for module, names in page.imports(public).items():
        lines.append(f"| `{module}` | {', '.join(f'`{name}`' for name in names)} |")
    if page.shared:
        lines += ["", page.shared]
    for path in page.paths:
        owner = path.rpartition(".")[2]
        lines += ["", f"::: {path}", "    options:"]
        members = page.members.get(owner, ())
        lines += [f"      members: [{', '.join(members)}]"]
        if owner in page.no_call:
            lines += ["      show_signature: false", "      separate_signature: false"]
    return "\n".join(lines) + "\n"


def index_text(pages: tuple[Page, ...] = PAGES) -> str:
    """Return the text of the first page of the reference."""
    lines = [
        "# API reference",
        "",
        "This part is for people who write device types of their own. To draw a panel with the "
        "types that ferrule has, you don't need it. Read the "
        "[Quickstart](../getting-started/quickstart.md) and "
        "[Core concepts](../getting-started/concepts.md).",
        "",
        "Before you write a type, read "
        "[Your own devices](../getting-started/concepts.md#your-own-devices). It has the smallest "
        "type that works. Most types need `Device`, a part or two, and `Return`.",
        "",
        "| Page | Names |",
        "| --- | --- |",
    ]
    for page in pages:
        names = ", ".join(f"`{path.rpartition('.')[2]}`" for path in page.paths)
        lines.append(f"| [{page.title}](api/{page.slug}.md) | {names} |")
    lines += ["", "A release of ferrule can still change any of these names."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the pages of the API reference.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs_build")
    args = parser.parse_args()
    for wrong, fix in (
        (problems(), "The API reference is out of date. Correct PAGES in docs/gen_reference.py:"),
        (docstring_problems(), "Correct these docstrings, which the API reference shows:"),
    ):
        if wrong:
            raise SystemExit("\n".join([fix, *(f"  {line}" for line in wrong)]))
    folder = args.output_dir / REFERENCE
    (folder / "api").mkdir(parents=True, exist_ok=True)
    (folder / "index.md").write_text(index_text(), encoding="utf-8", newline="\n")
    public = public_names()
    for page in PAGES:
        file = folder / "api" / f"{page.slug}.md"
        file.write_text(page_text(page, public), encoding="utf-8", newline="\n")
    print(f"Wrote {len(PAGES) + 1} pages of the API reference.")


if __name__ == "__main__":
    main()
