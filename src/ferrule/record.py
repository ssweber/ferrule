"""Run a drawing file into a fresh project."""

from __future__ import annotations

import ast
import functools
import importlib
import linecache
import os
import site
import sys
import sysconfig
import types
from collections.abc import Mapping
from itertools import chain
from pathlib import Path

from ferrule.carets import keys_twice, place, reader
from ferrule.context import _active, current
from ferrule.declare import Cable, Location, Rail
from ferrule.device import Device, Ref
from ferrule.grammar import finish
from ferrule.hints import Names, Unrecorded, is_name, py_name
from ferrule.markings import Places, StartRef
from ferrule.names import bindings
from ferrule.project import Point, RecordedProject, file_key, labels_code
from ferrule.relays import RelayRef
from ferrule.strips import Strip

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))

STAR_MODULES = (
    "ferrule",
    "ferrule.device",
    "ferrule.parts",
    "ferrule.quantities",
    "ferrule.rules",
    "ferrule.view",
    "ferrule.findings",
    "ferrule.contacts",
    "ferrule.hardware.generic",
    "ferrule.hardware.automationdirect",
)
"""The modules whose `__all__` lists names for a drawing file to import."""


def record(path: str | os.PathLike[str], *, source: str | None = None) -> RecordedProject:
    """Run the drawing file at *path* into a fresh project and return the project.

    *source* replaces the file's text and keeps its name for `file:line`, so a
    test can record a file with one line changed. Modules that the file
    imports from its own folder (other sheet files) run again for each record.
    A mistake in the drawing becomes a finding in `project.findings`, with
    its source line and caret filled in. Only a Python error stops the run.
    The project keeps the names that each file binds once it has run, so that
    a hint names a device as the file does.
    """
    file = Path(path).resolve()
    text = file.read_text(encoding="utf-8-sig") if source is None else source.lstrip("﻿")
    project = RecordedProject(file.stem, str(file))
    project._sources[str(file)] = text
    folder = str(file.parent)
    inside = _norm(folder) + os.sep
    module = types.ModuleType(file.stem)
    module.__file__ = str(file)
    previous = sys.modules.get(file.stem)
    token = _active.set(project)
    # The folder comes first, also when a test run has the folders of other drawings on the path.
    sys.path.insert(0, folder)
    # A sheet file imported earlier, outside record(), would not run again.
    for name in _drawing_modules(inside):
        del sys.modules[name]
    before = set(sys.modules)
    sys.modules[file.stem] = module
    try:
        exec(compile(text, str(file), "exec"), module.__dict__)
        finish(project)
        _read(project, module, str(file), text)
        for name in sorted(set(sys.modules) - before - {file.stem}):
            sheet = sys.modules[name]
            at = getattr(sheet, "__file__", None) or ""
            # A finding can point at a file that the drawing shares with others, outside its folder.
            if at.endswith(".py") and _own(sheet):
                linecache.checkcache(at)
                _read(project, sheet, at, "".join(linecache.getlines(at)))
    except NameError as err:
        line = _import_line(err.name)
        if line is not None:
            err.add_note(f"Add this line at the top of the file: {line}")
        raise
    finally:
        _active.reset(token)
        sys.path.remove(folder)
        # Forget the sheet files this record imported, so that the next record runs them.
        new = [(name, sys.modules[name]) for name in set(sys.modules) - before]
        for name in [x for x, sheet in new if x == file.stem or _own(sheet).startswith(inside)]:
            del sys.modules[name]
        if previous is not None:
            sys.modules[file.stem] = previous
    project.findings = place(project.findings, reader(project._sources), project.names)
    return project


def record_again(file: str) -> RecordedProject:
    """Record the drawing *file* again, and leave `sys.modules` as the test had it.

    Python runs only the files that it has forgotten, so this forgets each module that can be a
    file of the drawing. Those that the drawing imports then run.
    """
    loaded = dict(sys.modules)
    _forget()
    try:
        return record(file)
    finally:
        _forget()
        sys.modules.update(loaded)


def _forget() -> None:
    """Take out of `sys.modules` what is not installed, and each installed package that declares something.

    An installed package that only imports others that declare something stays.
    """
    plain = current()
    made = (plain.devices, plain.rails, plain.strips, plain.cables, plain.sheets)
    said = (plain.pin_decls, plain.spare_decls, plain.findings)
    declares = {x.where.file for x in chain(*made, *said)}
    # A package keeps its modules as attributes, so all of it goes. A debugger has to stay,
    # because it imports more of itself when it stops at a line of the drawing.
    tops = {
        name.partition(".")[0]
        for name, module in list(sys.modules.items())
        if (_own(module) or getattr(module, "__file__", None) in declares)
        and not name.startswith(("debugpy", "pydev", "_pydev"))
    }
    for name in [x for x in list(sys.modules) if x.partition(".")[0] in tops]:
        del sys.modules[name]


def _read(project: RecordedProject, module: types.ModuleType, file: str, text: str) -> None:
    """Add to *project* what the source *text* of *file* shows once *module* has run.

    That is the names that the file binds, and each key that a dict writes
    twice. Nothing of a file counts when somebody saved it with a syntax error
    while it ran.

    `record()` calls this for the drawing file and for each module that the
    drawing imports. It leaves out a module of an installed package. It also
    leaves out a module outside the drawing's folder that Python has imported
    before, such as in an earlier `record()` of the same process.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        project._names[file_key(file)] = Names({}, frozenset(vars(module)))
        return
    project._names[file_key(file)] = _names(vars(module), tree)
    project.findings += keys_twice(file, text, tree)


def _names(namespace: Mapping[str, object], tree: ast.Module) -> Names:
    """Return the names that the hints for one file use: its *namespace* once *tree* has run.

    A reader pastes code far above the end of the file. So a name counts for a
    thing only when the file binds it once, and no loop or function binds it. A
    name that starts with `_` counts when the thing has no other name.
    """
    times = bindings(tree)
    own = frozenset(times)
    stars: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.names[0].name != "*":
            continue
        sheet = sys.modules.get(node.module or "")
        if node.level or sheet is None:
            # The import can bind each name of the file, so none is sure.
            return Names({}, frozenset(namespace) | own)
        for name in getattr(sheet, "__all__", vars(sheet)):
            alone = node in tree.body and name not in own
            if alone and namespace.get(name) is getattr(sheet, name):
                stars.add(name)
            else:
                # The file binds the name too, or deletes it, or may not run the import.
                times[name] += 2
    bound: dict[object, str] = {}
    for name in sorted(namespace, key=lambda name: name.startswith("_")):
        if (times[name] or name in stars) and times[name] < 2 and is_name(name) and name != "_":
            for what in _things(namespace[name]):
                bound.setdefault(what, name)
    # A hint that declares a rail gives it one name in both places, so not the tag of another rail.
    tags = {py_name(what.name) for what in bound if isinstance(what, Rail)}
    return Names(bound, frozenset(namespace) | frozenset(times) | tags)


def _things(value: object) -> list[object]:
    """Return the thing of the drawing that *value* is, as `Names.bound` has it, or nothing.

    A part with a `.nc`, or a family of contacts that a row picks one of, is
    not the part itself, so it is none. A part with a wire number and details,
    such as a color, is there without the details too, because they belong to
    the number.
    """
    match value:
        case Rail() | Point() | Location():
            return [value]
        case Device() | Places():
            return [vars(value).get("_rec") or Unrecorded(value)]
        case RelayRef():
            return [value.relay] if value.plain else []
        case StartRef():
            return [(value.device._rec, value.part, value.spot_text)]
        case Ref() if value.part is not None and not value._side:
            named = value.device._rec.named_part(value.part)
            calls = [labels_code(value.labels, value.details)]
            if value.labels and value.details:
                calls.append(labels_code(value.labels))
            return [(*named, call) if call else named for call in calls]
        case _:
            return []


def _import_line(name: str | None) -> str | None:
    """Return the line that imports *name* from the first ferrule module that lists it, or None.

    The modules are imported here, and not at the top, because the recorder
    needs no catalog.
    """
    for module in STAR_MODULES:
        if name in importlib.import_module(module).__all__:
            return f"from {module} import {name}"
    return None


def _drawing_modules(inside: str) -> list[str]:
    """Return the modules in the folder *inside* that hold declarations: sheet files imported before."""
    found = []
    for name, module in list(sys.modules.items()):
        if _own(module).startswith(inside) and any(
            isinstance(value, Device | Location | Rail | Strip | Cable)
            for value in vars(module).values()
        ):
            found.append(name)
    return found


def _own(module: types.ModuleType) -> str:
    """Return the path of *module*, or "" when it belongs to Python, ferrule or an installed package."""
    # A package with no `__init__.py` has no file, only folders. Some modules import on `getattr()`.
    known = getattr(module, "__dict__", {})
    file = known.get("__file__") or next(iter(known.get("__path__") or ()), None)
    path = _norm(file) if file else ""
    # `uv run --with` adds the packages of a second environment, which is under none of the roots.
    installed = any(path.startswith(root + os.sep) for root in _installed_roots())
    return "" if installed or "site-packages" in path else path


@functools.cache
def _installed_roots() -> set[str]:
    # A virtual environment inside the drawing's folder holds ferrule itself.
    roots = {sys.prefix, sys.base_prefix, sys.exec_prefix, _PACKAGE_DIR}
    paths = sysconfig.get_paths()
    roots.update(paths[k] for k in ("stdlib", "platstdlib", "purelib", "platlib") if k in paths)
    roots.update(getattr(site, "getsitepackages", list)())
    user = getattr(site, "getusersitepackages", lambda: None)()
    if user:
        roots.add(user)
    return {_norm(r) for r in roots if r}


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))
