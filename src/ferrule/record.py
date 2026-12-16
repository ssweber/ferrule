"""Run a drawing file into a fresh project."""

from __future__ import annotations

import os
import site
import sys
import sysconfig
import types
from pathlib import Path

from ferrule.carets import place, reader
from ferrule.context import _active
from ferrule.declare import Cable, Location, Rail, Strip
from ferrule.device import Device
from ferrule.findings import RecordError
from ferrule.grammar import finish
from ferrule.project import RecordedProject

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))


def record(path: str | os.PathLike[str], *, source: str | None = None) -> RecordedProject:
    """Run the drawing file at *path* into a fresh project and return the project.

    *source* replaces the file's text and keeps its name for `file:line`, so a
    test can record a file with one line changed. Modules that the file
    imports from its own folder (other sheet files) run again for each record.
    A mistake in the drawing becomes a finding in `project.findings`, with
    its source line and caret filled in. A statement the recorder can't
    record raises RecordError, and a Python error stops the run as usual.
    """
    file = Path(path).resolve()
    text = file.read_text(encoding="utf-8-sig") if source is None else source.lstrip("﻿")
    project = RecordedProject(file.stem, str(file))
    project._sources[str(file)] = text
    folder = str(file.parent)
    module = types.ModuleType(file.stem)
    module.__file__ = str(file)
    previous = sys.modules.get(file.stem)
    token = _active.set(project)
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    # A sheet file imported earlier, outside record(), would not run again.
    for name in _drawing_modules(folder):
        del sys.modules[name]
    before = set(sys.modules)
    sys.modules[file.stem] = module
    try:
        exec(compile(text, str(file), "exec"), module.__dict__)
        finish(project)
    except RecordError as err:
        err.finding = place([err.finding], reader(project._sources))[0]
        err.related = tuple(place(err.related, reader(project._sources)))
        raise
    finally:
        _active.reset(token)
        if added:
            sys.path.remove(folder)
        # Forget the sheet files this record imported, so that the next record runs them.
        for name in set(sys.modules) - before:
            if name == file.stem or _in_folder(sys.modules[name], folder):
                del sys.modules[name]
        if previous is not None:
            sys.modules[file.stem] = previous
    project.findings = place(project.findings, reader(project._sources))
    return project


def _drawing_modules(folder: str) -> list[str]:
    """Return the modules in *folder* that hold declarations: sheet files imported before."""
    found = []
    for name, module in list(sys.modules.items()):
        if _in_folder(module, folder) and any(
            isinstance(value, Device | Location | Rail | Strip | Cable)
            for value in vars(module).values()
        ):
            found.append(name)
    return found


def _in_folder(module: types.ModuleType, folder: str) -> bool:
    """Say whether *module* was loaded from *folder*, outside any installed packages."""
    file = getattr(module, "__file__", None)
    if not file:
        return False
    path = _norm(file)
    if not path.startswith(_norm(folder) + os.sep):
        return False
    return not any(path.startswith(root + os.sep) for root in _installed_roots())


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
