"""A tag that changed in the drawing gets one warning, and the lock fits after its hint.

`follow()` does what a hint says to the letter. It replaces each text in the whole lock, as the
replace command of an editor does.
"""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest
from any_lock import write_any_lock
from crossed import HYPOTHESIS
from test_lock import DRAWINGS, build

import ferrule
from ferrule import BuiltProject, cli
from ferrule.findings import Finding
from ferrule.ids import tag_of

LOCK = ferrule.lock.lock_path("panel.py").name
HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
P, M = Rail.supply("P", neutral="M", volts="24vdc")
with Location("Main"):
    TB = Strip("TB", T=Terminals(4))
"""
TYPES = {
    "LS": 'LimitSwitch("{}")',
    "R": 'ControlRelay("{}", contacts="DPDT"){}',
    "LT": 'PilotLight("{}")',
    "TD": 'TimerRelay("{}", timed="NO", on_delay="5 s")',
    "FU": 'Fuse("{}")',
    "PX": 'Sensor("{}")',
}


def drawing(*rows: str, **tags: str) -> str:
    """Return a drawing with *rows* and the devices that they name.

    LS1 in a row is a limit switch with the tag LS1, or the tag that *tags* has for it.
    """
    text, devices = "\n".join(rows), ""
    for name in sorted({*re.findall(r"\b(?:LS|R|LT|TD|FU|PX)[0-9]+\b", text)}):
        used = f"{name}.contact" in text
        spare = "" if used else '.spare("contact[1]", "contact[2]")'
        tag = tags.get(name, name).replace('"', '\\"')
        devices += f"    {name} = {TYPES[name.rstrip('0123456789')].format(tag, spare)}\n"
    body = "".join(f"        {row}\n" for row in rows)
    return f'{HEAD}{devices}with Sheet("S"):\n    with power(P, ret=M):\n{body}'


def edited(folder: Path, before: str, after: str) -> BuiltProject:
    """Lock the drawing *before*, and return the build of *after* with that lock."""
    first = build(folder / "panel.py", before)
    assert not first.errors, first.errors
    assert ferrule.write_lock(first)
    built = build(folder / "panel.py", after)
    assert not built.errors, built.errors
    return built


def about_lock(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code.startswith("lock-")]


def warned(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code == "lock-renamed"]


def renames(built: BuiltProject) -> dict[str, list[str]]:
    """Return the tag of the lock in each warning, with the tags that it can be now."""
    found = {}
    for f in built.findings:
        if f.code == "lock-renamed":
            assert f.level == "warning"
            old = re.match(r"The drawing has no (.*), which has ", f.problem)
            assert old is not None, f.problem
            found[old[1]] = re.findall(r"[iI]f \S.* is (\S+) now,", f.hint.replace(". Or, ", "\n"))
    return found


def follow(built: BuiltProject, *hints: str) -> BuiltProject:
    """Replace in the lock what the first way of each of *hints* says, and build again."""
    path = Path(built.file or "")
    lock = ferrule.lock.lock_path(path)
    text = lock.read_text(encoding="utf-8")
    for hint in hints:
        way, in_, rest = hint.partition(f" in {lock.name}. ")
        assert in_ and "Do that before you run `ferrule lock`" in rest, hint
        pairs = re.findall(r"`([^`]+)` with `([^`]+)`", way)
        assert pairs and any(old in text for old, _ in pairs), hint
        for old, new in pairs:
            text = text.replace(old, new)
    lock.write_text(text, encoding="utf-8")
    return build(path, path.read_text(encoding="utf-8"))


def numbers(built: BuiltProject, tags: dict[str, str]) -> list[tuple[str, ...]]:
    """Return the two ends and the number of each wire. *tags* has the older name of a tag."""

    def end(node: object) -> str:
        tag, colon, pin = str(node).partition(":")
        return f"{tags.get(tag, tag) if colon else tag}{colon}{pin}"

    wires = [w for w in built.wires if w.kind != "bar"]
    return sorted((*sorted((end(w.start), end(w.end))), w.number or "") for w in wires)


ROWS = (
    "with wire(LS1.no): load(R1)",
    "with wire(R1.contact[1].no): load(LT1)",
    "with wire(LS2.no): load(LT2)",
)
SEAL_IN = ("with wire(Or(LS1.no, R1.contact[1].no)): load(R1)", *ROWS[2:])
TWO_COILS = ("with wire(LS1.no):", "    load(R1)", "    load(R2)")
THREE_COILS = (*TWO_COILS, "    load(R3)")
STRIP = ("with wire(LS1.no, TB[1]): load(R1)", "with wire(LS2.no, TB[2]): load(R2)")


# ── a tag that changed ────────────────────────────────────────────


def test_the_warning(tmp_path: Path) -> None:
    built = edited(tmp_path, drawing(*ROWS), drawing(*ROWS, R1="CR1"))
    (warning,) = warned(built)
    assert (warning.code, warning.level, warning.problem, warning.hint) == (
        "lock-renamed",
        "warning",
        "The drawing has no R1, which has 4 wires in the lock. CR1 is wired the same way.",
        f"if R1 is CR1 now, replace `R1:` with `CR1:` in {LOCK}. Do that before you run "
        "`ferrule lock`, and the wires keep their numbers and terminals. If R1 is gone, leave the "
        "lock as it is",
    )
    drawn, locked = warning.frames
    assert drawn.lines[0].startswith("R1 = ControlRelay(") and drawn.caret == (0, 18, 5)
    assert (locked.where.file, locked.token) == (
        str(tmp_path / LOCK),
        "P > R1:11",
    )


def test_the_hint_names_the_lock_that_the_build_read(tmp_path: Path) -> None:
    lock, path = tmp_path / "other.lock", tmp_path / "panel.py"
    ferrule.write_lock(build(path, drawing(*ROWS)), lock)
    path.write_text(drawing(*ROWS, R1="CR1"), encoding="utf-8")
    (warning,) = warned(ferrule.build(ferrule.record(path), lock=lock))
    assert "replace `R1:` with `CR1:` in other.lock. Do" in warning.hint


@pytest.mark.parametrize(
    ("rows", "tags"),
    [
        pytest.param(ROWS, {"R1": "CR1"}, id="one"),
        pytest.param(ROWS, {"R1": "CR1", "LS1": "S1"}, id="both ends of a wire"),
        pytest.param(ROWS, {"R1": "CR1", "LS1": "S1", "LS2": "S2"}, id="three"),
        pytest.param(SEAL_IN, {"R1": "CR1"}, id="a wire from the device to itself"),
        pytest.param(THREE_COILS, {"R2": "CR2"}, id="in a row of jumpers"),
        pytest.param(STRIP, {"TB": "X1"}, id="a strip"),
        pytest.param(STRIP, {"TB": "X1", "R1": "CR1"}, id="a strip and a device on it"),
        pytest.param(ROWS, {"R1": "M"}, id="the name of a rail"),
        pytest.param(ROWS, {"R1": 'K "1" \\\\ 2'}, id="a quote, a backslash and blanks"),
    ],
)
def test_the_wires_keep_their_numbers(
    tmp_path: Path, rows: tuple[str, ...], tags: dict[str, str]
) -> None:
    before, then = drawing(*rows), drawing(*rows, **tags)
    if "TB" in tags:
        then = then.replace('Strip("TB"', f'Strip("{tags["TB"]}"')
    first = numbers(build(tmp_path / "panel.py", before), {})
    built = edited(tmp_path, before, then)
    # The wire between two new tags has no number of the lock. The hint about one of them gives it
    # back, and the next build then finds the other one.
    done = 0
    while done < len(tags):
        warnings = warned(built)
        assert warnings
        built = follow(built, *(w.hint for w in warnings))
        done += len(warnings)
    assert done == len(tags) and about_lock(built) == [] and not built.draft
    older = {new.replace("\\\\", "\\"): old for old, new in tags.items()}
    assert numbers(built, older) == first


def test_a_tag_in_quotes_is_written_as_in_the_lock(tmp_path: Path) -> None:
    built = edited(tmp_path, drawing(*ROWS, R1='R "1"'), drawing(*ROWS, R1="CR1"))
    (warning,) = warned(built)
    assert 'if R "1" is CR1 now, replace `R \\"1\\":` with `CR1:`' in warning.hint
    assert about_lock(follow(built, warning.hint)) == []


@pytest.mark.parametrize("other", ["CR1", "cr1", "R1 R1"])
def test_another_tag_that_ends_like_the_old_one(tmp_path: Path, other: str) -> None:
    built = edited(tmp_path, drawing(*STRIP, R2=other), drawing(*STRIP, R1="K1", R2=other))
    (warning,) = warned(built)
    assert 'replace `"R1:` with `"K1:` and `> R1:` with `> K1:` in' in warning.hint
    assert about_lock(follow(built, warning.hint)) == []


def test_two_hints_in_either_order(tmp_path: Path) -> None:
    # The first hint can put SR1 in the lock, which has the text of the second one in it.
    built = edited(tmp_path, drawing(*STRIP), drawing(*STRIP, R1="K1", R2="SR1"))
    hints = {old: f.hint for old, f in zip(renames(built), warned(built), strict=True)}
    assert hints.keys() == {"R1", "R2"}
    assert about_lock(follow(built, hints["R2"], hints["R1"])) == []


EDITS = {
    "a contact on other pins": [ROWS[0], ROWS[1].replace("[1].no", "[2].no"), ROWS[2]],
    "the other side of a contact": [ROWS[0], ROWS[1].replace(".no", ".nc"), ROWS[2]],
    "a wire less": [ROWS[0], ROWS[2]],
    "a wire more": [*ROWS, "with wire(R1.contact[2].no): load(LT3)"],
}


@pytest.mark.parametrize("after", EDITS.values(), ids=EDITS)
def test_a_tag_that_changed_together_with_its_wires(tmp_path: Path, after: list[str]) -> None:
    built = edited(tmp_path, drawing(*ROWS), drawing(*after, R1="CR1"))
    # It can be another device. The work in the panel is listed in full.
    assert {f.code for f in about_lock(built)} == {"lock-changed"}
    assert "R1:" in about_lock(built)[0].message


def test_every_changed_wire_is_still_listed(tmp_path: Path) -> None:
    rows = [f"with wire(LS{n}.no): load(LT{n})" for n in (1, 2, 3)]
    after = [rows[0], rows[2].replace("LT3", "LT4")]
    built = edited(tmp_path, drawing(*rows), drawing(*after))
    assert renames(built) == {"LT3": ["LT4"]}
    # LT3 can be gone, and LT2 is on the same rail. A person has to know of both.
    said = " ".join(f.message for f in about_lock(built) if f.code == "lock-changed")
    for end in ("LT2:X1", "LT2:X2", "LT3:X1", "LT3:X2"):
        assert re.search(rf"Take out [^.]*{end}", said), end


def test_both_ends_of_a_wire_with_only_rails_beside_them(tmp_path: Path) -> None:
    # The lock and the drawing share only the numbers of the rails. A row that was replaced by
    # another one looks the same.
    row = "with wire(LS1.no): load(R1)"
    built = edited(tmp_path, drawing(row), drawing(row, LS1="S1", R1="K1"))
    assert renames(built) == {}
    assert {f.code for f in about_lock(built)} == {"lock-changed"}


# ── more than one tag fits ────────────────────────────────────────


def test_two_new_tags_that_fit_one_old_tag(tmp_path: Path) -> None:
    built = edited(tmp_path, drawing(*TWO_COILS[:2]), drawing(*TWO_COILS, R1="K1", R2="K2"))
    (warning,) = warned(built)
    assert warning.problem == (
        "The drawing has no R1, which has 2 wires in the lock. K1 and K2 are wired the same way."
    )
    assert warning.hint.startswith(
        f"if R1 is K1 now, replace `R1:` with `K1:` in {LOCK}. Or, if R1 is K2 now, replace "
        f"`R1:` with `K2:` in {LOCK}. Do that before"
    )
    # It points at both devices and at the lock.
    assert [f.token for f in warning.frames] == ['"K1"', '"K2"', "LS1:14 > R1:A1"]


def test_one_new_tag_that_fits_two_old_tags(tmp_path: Path) -> None:
    built = edited(tmp_path, drawing(*TWO_COILS), drawing(*TWO_COILS[:2], R1="K1"))
    assert renames(built) == {"R1": ["K1"], "R2": ["K1"]}


def test_two_coils_in_parallel_that_both_changed(tmp_path: Path) -> None:
    built = edited(tmp_path, drawing(*TWO_COILS), drawing(*TWO_COILS, R1="K1", R2="K2"))
    assert renames(built) == {"R1": ["K1", "K2"], "R2": ["K1", "K2"]}


def test_the_tag_with_more_wires_in_common_is_the_only_one(tmp_path: Path) -> None:
    rows = (*TWO_COILS, "with wire(R1.contact[1].no): load(LT1)")
    built = edited(tmp_path, drawing(*rows), drawing(*rows, R1="K1", R2="K2"))
    assert renames(built) == {"R1": ["K1"], "R2": ["K2"]}


def test_a_strip_and_a_cable_that_both_changed(tmp_path: Path) -> None:
    before = """\
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
PANEL, FIELD = Location("Panel"), Location("Field")
with PANEL:
    TB1 = Strip("TB1", T=Terminals(8, wires=4))
    R1 = ControlRelay("R1").spare("contact")
with FIELD: LS1 = LimitSwitch("LS1")
W1 = Cable("W1", cores=2, ends=(PANEL, FIELD))
with Sheet("Rows"):
    with power(P, ret=N):
        with wire(TB1[1], W1[1], LS1.no, W1[2], TB1[2]): load(R1)
"""
    after = before.replace('"TB1"', '"X1"').replace('"W1"', '"CBL7"')
    built = edited(tmp_path, before, after)
    # Both have the same numbers at terminals 1 and 2, so the hint names both tags.
    assert renames(built) == {"TB1": ["CBL7", "X1"], "W1": ["CBL7", "X1"]}


# ── another device ────────────────────────────────────────────────

FUSED = (
    "with wire(FU1):",
    "    with wire(LS1.no): load(R1)",
    "    with wire(LS2.no): load(R2)",
    "    with wire(LS3.no): load(R3)",
)
OTHERS = {
    "a device that was taken out": (ROWS, [ROWS[0].replace("R1", "LT1"), ROWS[2]]),
    "a row that was taken out": (ROWS, ROWS[:2]),
    "a device that was added": (ROWS, [*ROWS, "with wire(LS2.nc): load(LT3)"]),
    "a device out, and one in another row": (
        ROWS,
        [ROWS[0], ROWS[1].replace("LT1", "R2"), ROWS[2].replace("LS2.no", "LS2.no, LS3.no")],
    ),
    "a row out and another one in": (ROWS, [*ROWS[:2], "with wire(LS3.no): load(LT3)"]),
    "a relay that became a timer": (
        ROWS,
        [row.replace("R1", "TD1").replace(".contact[1].no", "") for row in ROWS],
    ),
}


@pytest.mark.parametrize(("before", "after"), OTHERS.values(), ids=OTHERS)
def test_another_device_has_no_warning(
    tmp_path: Path, before: tuple[str, ...], after: list[str]
) -> None:
    built = edited(tmp_path, drawing(*before), drawing(*after))
    assert renames(built) == {}
    assert {f.code for f in about_lock(built)} <= {"lock-changed"}


def test_another_device_in_the_same_place_looks_like_a_new_tag(tmp_path: Path) -> None:
    # The lock holds no type, so the hint says what to do when the old device is gone.
    after = [*FUSED[:3], FUSED[3].replace("3", "4")]
    built = edited(tmp_path, drawing(*FUSED), drawing(*after))
    assert renames(built) == {"LS3": ["LS4"]}
    (warning,) = warned(built)
    assert warning.hint.startswith("if LS3 is LS4 now, ")
    assert warning.hint.endswith("If LS3 is gone, leave the lock as it is")


def test_a_mistake_in_the_drawing_leaves_the_warning_out(tmp_path: Path) -> None:
    edited(tmp_path, drawing(*ROWS), drawing(*ROWS))
    text = drawing(*ROWS, R1="CR1").replace("load(LT2)", "load(LT2.nothing)")
    built = build(tmp_path / "panel.py", text)
    # Without its row, a device would seem to be gone.
    assert built.errors and about_lock(built) == []


# ── the command in a hint ─────────────────────────────────────────


@pytest.mark.parametrize("form", [[], ["--json"]])
@pytest.mark.parametrize("uv", [True, False])
def test_a_hint_names_the_command_as_the_user_types_it(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    uv: bool,
    form: list[str],
) -> None:
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    if uv:
        monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    edited(tmp_path, drawing(*ROWS), drawing(*ROWS[:2], R1="CR1"))
    assert cli.main(["check", str(tmp_path / "panel.py"), *form]) == 0
    out = capsys.readouterr().out
    run = "`uv run ferrule lock`" if uv else "`ferrule lock`"
    assert f"before you run {run}" in out and f"{run} writes this change" in out
    assert out.count("ferrule lock`") == out.count(run)


# ── every drawing ─────────────────────────────────────────────────


def _declared(text: str, built: BuiltProject) -> list[str]:
    """Return each tag with a wire that *text* writes as the first value of one call."""
    tags = {tag_of(end) for w in built.wires for end in (w.start, w.end)} - {None}
    return sorted(tag for tag in tags if tag and text.count(f'("{tag}"') == 1)


@pytest.mark.parametrize(
    ("name", "seed"),
    [
        pytest.param(name, seed, id=f"{name}, {seed}", marks=[HYPOTHESIS] if seed else [])
        for name in DRAWINGS
        for seed in range(8)
    ],
)
def test_new_tags_in_any_drawing(tmp_path: Path, name: str, seed: int) -> None:
    """Change one tag and follow the hint. Then change about half of the tags at once."""
    text, rng, path = DRAWINGS[name], random.Random(seed), tmp_path / "panel.py"
    first = build(path, text)
    if not (tags := _declared(text, first)) or first.errors:
        pytest.skip("the drawing has an error, or writes no tag of a device with a wire")
    write_any_lock(first)
    lock = ferrule.lock.lock_path(path)
    locked = lock.read_text(encoding="utf-8")
    old = rng.choice(tags)
    new = rng.choice(["NEW", f"C{old}"])
    built = build(path, text.replace(f'("{old}"', f'("{new}"'))
    assert renames(built) == {old: [new]}
    (warning,) = warned(built)
    again = follow(built, warning.hint)
    assert about_lock(again) == [] and again.lock_after == again.lock_text
    assert numbers(again, {new: old}) == numbers(first, {})

    lock.write_text(locked, encoding="utf-8")
    news = {tag: f"NEW{i}" for i, tag in enumerate(tags) if rng.random() < 0.5}
    for tag, other in news.items():
        text = text.replace(f'("{tag}"', f'("{other}"')
    # A tag whose neighbors all changed can have no warning. No warning leaves the right tag out.
    for tag, found in renames(build(path, text)).items():
        assert news[tag] in found
