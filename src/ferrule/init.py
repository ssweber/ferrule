"""Start a project: ask a few questions, and write `ferrule.toml` and a first drawing.

`ferrule init` writes both files in the current folder, and never over a file
that is there. The drawing is named after the package. It is a relay with a
stop button, a start button and a light, and it builds with no finding when
`init` writes the settings too.
`ferrule.toml` has the style, and other settings only where they differ
from ferrule's defaults. When this folder or one above it has settings
already, they stay in use: the command asks only for the texts of the
package, and writes only the drawing.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from keyword import kwlist
from pathlib import Path

from ferrule.config import preset
from ferrule.style import PAPERS, STYLE

# The key is the text that the list prints. The value has the lines for ferrule.toml and the usual
# paper.
_LOOKS = {
    "US: a ladder with US symbols": ('style = "us"\n', "11x17"),
    "IEC: circuits down the page with IEC symbols": ('style = "iec"\n', "A3"),
    "Ladder with IEC symbols": ('style = "iec"\ncircuits = "horizontal"\n', "11x17"),
}

# Each question: its key, its text and its choices. The first four keys are those of `Project(...)`.
_QUESTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("name", "Name of the package", ()),
    ("description", "Description", ()),
    ("company", "Company", ()),
    ("drawn_by", "Designer", ()),
    ("look", "Look", tuple(_LOOKS)),
    ("size", "Sheet size", tuple(PAPERS)),
)

_COMMENT = """\
# How the pages look, and what you can change: https://github.com/ssweber/ferrule/blob/main/docs/getting-started/look.md
"""

_DRAWING = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, PilotLight, Pushbutton

Project({project})

with Location("Panel"):
    L, N  = Rail.supply("L", neutral="N", volts="120vac")
    stop  = Pushbutton("PB1", "Stop", contacts="NC")
    start = Pushbutton("PB2", "Start", contacts="NO")
    run   = ControlRelay("CR1", "Run", contacts="NO NO")
    light = PilotLight("PL1", "Running")

with Sheet("Control"):
    with power(L, ret=N):
        with wire(stop.nc, Or(start, run.contact[1])):  load(run)
        with wire(run.contact[2]):                      load(light)
"""

# Windows opens a device for a name such as CON.py. A drawing with the name of a Python module
# would hide that module.
_DEVICE = re.compile(r"con|prn|aux|nul|(com|lpt)[0-9]")
_TAKEN = {*kwlist, *sys.stdlib_module_names, "ferrule"}


def start() -> int:
    """Ask the questions, write the files in the current folder, and return the exit code."""
    defaults = {"name": _folder_title(), "look": next(iter(_LOOKS))}
    if _refused(_file_name(defaults["name"])):
        return 1
    there = preset(Path("panel.py")).file
    if there is not None:
        print(f"ferrule reads its settings from {there}, so this asks only about the package.")
    print("Enter takes the answer in brackets. Ctrl+C stops and writes nothing.\n")
    answers: dict[str, str] = {}
    settings = _COMMENT
    try:
        for key, text, choices in _QUESTIONS if there is None else _QUESTIONS[:4]:
            answers[key] = _ask(text, choices, defaults.get(key, ""))
            if key == "name" and _refused(_file_name(answers["name"])):
                return 1
            if key == "look":
                look, defaults["size"] = _LOOKS[answers["look"]]
                settings += look
            if key == "size" and PAPERS[answers["size"]] != STYLE.sheet_size:
                settings += f'sheet_size = "{answers["size"]}"\n'
    # Input from a pipe can hold bytes that Python can't decode.
    except (KeyboardInterrupt, EOFError, UnicodeDecodeError):
        print("\nStopped. ferrule init wrote nothing.")
        return 1
    drawing = _file_name(answers["name"])
    files = {drawing: _drawing(answers)}
    if there is None:
        files = {"ferrule.toml": settings, **files}
    print()
    for name, content in files.items():
        try:
            # "x" fails when the file is there.
            with open(name, "x", encoding="utf-8", newline="\n") as file:
                file.write(content)
        except OSError as err:
            print(f"Could not write {name}: {err.strerror}.")
            return 1
        print(f"Wrote {name}.")
    # In a uv project the command `ferrule` is not on the path. `uv run` sets this variable. uv
    # doesn't document it, so a test starts a real `uv run`.
    run = "uv run " if "UV_RUN_RECURSION_DEPTH" in os.environ else ""
    print(f"\nNext, draw the pages:\n\n    {run}ferrule build {drawing}")
    return 0


def _refused(drawing: str) -> bool:
    """Say whether this folder has the file *drawing* or the lock of a project, and print which."""
    for name in (drawing, "ferrule.lock"):
        if Path(name).exists():
            print(f"This folder already has a file {name}, so ferrule init wrote nothing.")
            print("Run it in an empty folder.")
            return True
    return False


def _ask(text: str, choices: tuple[str, ...], default: str) -> str:
    """Return the answer to the question *text*, and ask again until it is a number of *choices*."""
    if not choices:
        return _plain(input(f"{text} [{default or 'leave out'}]: ")) or default
    numbers = {str(n): choice for n, choice in enumerate(choices, 1)}
    while True:
        print("\n".join(["", f"{text}:", *(f"  {n}  {each}" for n, each in numbers.items())]))
        answer = _plain(input(f"Number [{choices.index(default) + 1}]: "))
        if found := numbers.get(answer) if answer else default:
            return found
        print(f'"{answer}" is not in the list. Type a number from 1 to {len(choices)}.')


def _plain(text: str) -> str:
    """Return *text* on one line, with a space for each run of spaces and unprintable characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _folder_title() -> str:
    """Return the name of the current folder as a title: `Bottling Line 2` for `bottling-line_2`."""
    words = re.split(r"[\s_-]+", _plain(Path.cwd().name))
    return " ".join(word[:1].upper() + word[1:] for word in words if word) or "Panel"


def _file_name(name: str) -> str:
    """Return the file name of the drawing of the package *name*, which Python can import too."""
    letters = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^a-z0-9]+", "_", letters)[:40].strip("_")
    if not stem.isidentifier() or _DEVICE.fullmatch(stem) or stem in _TAKEN:
        stem = f"panel_{stem}".strip("_")
    return f"{stem}.py"


def _drawing(answers: dict[str, str]) -> str:
    """Return the text of the first drawing, with the answers in its `Project(...)`."""
    # Each text is printable, and JSON writes such a text as Python does.
    texts = [json.dumps(answers["name"], ensure_ascii=False)]
    for key in ("description", "company", "drawn_by"):
        if answers[key]:
            texts.append(f"{key}={json.dumps(answers[key], ensure_ascii=False)}")
    return _DRAWING.format(project=",\n        ".join(texts))
