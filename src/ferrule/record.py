"""Run a drawing file into a fresh project."""

from __future__ import annotations

import ast
import contextlib
import functools
import importlib
import linecache
import os
import site
import sys
import sysconfig
import types
from collections.abc import Mapping
from contextvars import ContextVar
from importlib.machinery import ModuleSpec
from itertools import accumulate, chain
from pathlib import Path
from typing import Any

from ferrule.carets import keys_twice, place, reader
from ferrule.context import _active, current, where
from ferrule.declare import Location, Rail
from ferrule.device import Device, Ref
from ferrule.findings import shown
from ferrule.grammar import finish
from ferrule.hints import Names, Unrecorded, is_name, py_name
from ferrule.markings import Places, StartRef
from ferrule.names import bindings
from ferrule.project import Point, RecordedProject, file_key, labels_code
from ferrule.relays import RelayRef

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

# The files that `record()` runs now, the outermost first. A drawing can record another one.
_running: ContextVar[tuple[str, ...]] = ContextVar("ferrule_running", default=())


def record(path: str | os.PathLike[str], *, source: str | None = None) -> RecordedProject:
    """Run the drawing file at *path* into a fresh project and return the project.

    *source* replaces the file's text and keeps its name for `file:line`, so a
    test can record a file with one line changed. A mistake in the drawing
    becomes a finding in `project.findings`, with its source line and caret
    filled in. Only a Python error stops the run. The project keeps the names
    that each file binds once it has run, so that a hint names a device as the
    file does.

    A drawing in a package runs under its full name (`module_name`), after the
    `__init__.py` of each package around it. When one of these imports the
    drawing, Python reads the file itself, so *source* is a ValueError there.

    Python runs an imported file only once. So `record()` first takes each
    module that can be a file of a drawing out of `sys.modules`
    (`_drawing_modules`). Then the files that the drawing imports run again. A
    module that declares nothing runs again too, because it can import a
    sheet. So the record doesn't see a value that a test patched in such a
    module. Afterwards the caller has the modules that it had before. All
    threads share `sys.modules`, so don't record in two threads at once.

    A file that the drawing imports can't record that drawing while Python
    imports it, because it would run again for each record, without end.
    """
    file = Path(path).resolve()
    if str(file) in _running.get():
        at = where()
        raise RuntimeError(
            f"Recording {file.name} runs {shown(at.file)}, line {at.line}, which records {file.name} "
            f"again, and so on without end. Make that call after the import: in a function, or in a "
            f"file that {file.name} doesn't import. In a script, put it under "
            '`if __name__ == "__main__":`'
        )
    text = file.read_text(encoding="utf-8-sig") if source is None else source.lstrip("﻿")
    project = RecordedProject(file.stem, str(file))
    project._sources[str(file)] = text
    full, top = module_name(file)
    folder, inside = str(top), top != file.parent
    package = full.rpartition(".")[0] if inside else ""
    loaded = dict(sys.modules)
    aside = _drawing_modules(loaded, current())
    stay = loaded.keys() - aside
    token, outer = _active.set(project), _running.set((*_running.get(), str(file)))
    # The folder comes first, also when a test run has the folders of other drawings on the path.
    sys.path.insert(0, folder)
    try:
        for name in aside:
            del sys.modules[name]
        if package:
            importlib.import_module(package)
        # The `__init__.py` of a package can import the drawing, and it runs only once.
        module = None if full in stay else sys.modules.get(full)
        if module is None:
            module = sys.modules[full] = types.ModuleType(full)
            module.__file__ = str(file)
            if inside:
                module.__spec__ = ModuleSpec(full, None, is_package=file.stem == "__init__")
                module.__package__ = module.__spec__.parent
                if module.__package__ == full:
                    module.__path__ = [str(file.parent)]
            exec(compile(text, str(file), "exec"), module.__dict__)
        elif source is not None:
            raise ValueError(f"The __init__.py of {package} imports {file.name}, so drop source=")
        finish(project)
        _read(project, module, str(file), text)
        for name in sorted(sys.modules.keys() - stay - {full}):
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
    except ModuleNotFoundError as err:
        if package and (file.parent / f"{err.name}.py").is_file():
            err.add_note(
                f"The folder {file.parent.name} has an __init__.py, so it is a package. "
                f"Import {package}.{err.name}, for example with `from .{err.name} import *`"
            )
        raise
    finally:
        _active.reset(token)
        _running.reset(outer)
        try:
            new = {name: sys.modules[name] for name in sys.modules.keys() - stay}
            # An installed package that declared nothing goes too when it has the drawing.
            around = {x for x in new if package and f"{package}.".startswith(f"{x}.")}
            for name in {full, *around, *_drawing_modules(new, project)}:
                gone = sys.modules.pop(name, None)
                parent, _, child = name.rpartition(".")
                # A package that stays has its new module as an attribute, and would import that.
                space = getattr(loaded[parent], "__dict__", {}) if parent in stay else {}
                if gone is not None and space.get(child) is gone:
                    del space[child]
        finally:
            sys.modules.update(loaded)
            sys.path.remove(folder)
    project.findings = place(project.findings, reader(project._sources), project.names)
    return project


def module_name(file: Path) -> tuple[str, Path]:
    """Return the name that Python imports *file* by, and the folder that it looks in for that name.

    It is `plant.line` for `plant/line.py` when `plant` has an `__init__.py`. As
    in pytest, the top package is the last folder upward that has one and whose
    name Python can import.
    """
    names, top = [file.stem], file.parent
    # No import can name a file such as line.v2.py, so it runs alone, outside the package.
    while "." not in names[-1] and top.name.isidentifier() and (top / "__init__.py").is_file():
        names.insert(0, top.name)
        top = top.parent
    if len(names) > 1 and names[-1] == "__init__":
        names.pop()
    return ".".join(names), top


def declaring(project: RecordedProject) -> set[str]:
    """Return the files that declare something in *project*, other than its `Project(...)`."""
    made = (project.locations, project.devices, project.rails, project.strips, project.cables)
    said = (project.sheets, project.pin_decls, project.spare_decls)
    return {x.where.file for x in chain(*made, *said)} | {x.at.file for x in project.mounts}


def reached(*modules: object) -> dict[str, types.ModuleType]:
    """Return the loaded files that *modules* import, also through each other, and their own files.

    The key is the path of the file. Files of Python, ferrule and installed packages are left out.
    """
    found: dict[str, types.ModuleType] = {}
    todo: list[Any] = [*modules]
    while todo:
        module = todo.pop()
        known = getattr(module, "__dict__", {})
        file = known.get("__file__")
        if not file or file in found or not _own(module):
            continue
        found[file] = module
        for name in _imported("".join(linecache.getlines(file)), known.get("__package__") or ""):
            # Python imports `plant` too for `plant.line`, and a name of a module can be a module.
            todo += map(sys.modules.get, accumulate(name.split("."), "{}.{}".format))
    return found


@functools.cache
def _imported(text: str, package: str) -> set[str]:
    """Return each name that a file of *package* with the source *text* imports, as `devices.X`."""
    names = set[str]()
    # Somebody can save a file with a mistake while the test runs.
    with contextlib.suppress(SyntaxError):
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import | ast.ImportFrom):
                base = [_base(node, package)] if isinstance(node, ast.ImportFrom) else []
                names |= {".".join([*base, x.name]) for x in node.names}
    return names


def _base(node: ast.ImportFrom, package: str) -> str:
    """Return the full name of the module that *node* imports from, in a file of *package*."""
    # One dot is the package of the file, and each further dot is the package around that one.
    above = package.split(".") if node.level else []
    return ".".join([*above[: len(above) + 1 - node.level], *filter(None, [node.module])])


def _drawing_modules(
    modules: Mapping[str, types.ModuleType], project: RecordedProject
) -> list[str]:
    """Return the names of the *modules* that can be files of a drawing.

    Those are each module that is not installed, and each installed one that
    declared something in *project*. A package keeps its modules as
    attributes, so all modules with the same top package go together. It never
    returns `__main__`, a debugger, a module of Python, or an installed package
    that only imports others that declare something.
    """
    declares = declaring(project) | {x.where.file for x in (*project.projects, *project.findings)}
    tops = set()
    for name, module in modules.items():
        top = name.partition(".")[0]
        # `breakpoint()` in a drawing can import `__main__`, and a debugger imports more of itself.
        # The prefixes are narrow, so that a drawing can have a file called pydevices.py.
        if top.startswith(("__main__", "debugpy", "pydevd", "pydev_", "pydevconsole", "_pydev")):
            continue
        file = getattr(module, "__dict__", {}).get("__file__")
        # `dataclasses.replace(LS1, tag="LS2")` declares a device in a file of Python. A second
        # `dataclasses` would not know the fields of the device types.
        if _own(module) or (file in declares and top not in sys.stdlib_module_names):
            tops.add(top)
    return [name for name in modules if name.partition(".")[0] in tops]


def _read(project: RecordedProject, module: types.ModuleType, file: str, text: str) -> None:
    """Add to *project* what the source *text* of *file* shows once *module* has run.

    That is the names that the file binds, and each key that a dict writes
    twice. Nothing of a file counts when somebody saved it with a syntax error
    while it ran.

    `record()` calls this for the drawing file and for each module that the
    drawing imports. It leaves out a module of an installed package.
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
        sheet = sys.modules.get(_base(node, str(namespace.get("__package__"))))
        if sheet is None:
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


def _own(module: types.ModuleType) -> bool:
    """Return whether *module* has a path that is not in Python, ferrule or an installed package."""
    # A package with no `__init__.py` has no file, only folders. Some modules import on `getattr()`.
    known = getattr(module, "__dict__", {})
    file = known.get("__file__") or next(iter(known.get("__path__") or ()), None)
    return bool(file) and not _installed(file)


@functools.cache
def _installed(file: str) -> bool:
    path = _norm(file)
    # `uv run --with` adds the packages of a second environment, which is under none of the roots.
    return "site-packages" in path or any(path.startswith(r + os.sep) for r in _installed_roots())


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
