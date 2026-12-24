"""The memory cap and the failing examples of the test run, in tests/conftest.py."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

GREEDY = """import time


def hold(text):
    held = b"x" * (400 << 20)
    time.sleep(60)
    assert held


def test_greedy():
    hold("a drawing")
"""


# The calls can't be printed here, because the argument of one has no repr.
UNPRINTABLE = (
    GREEDY.replace('"a drawing"', "Unprintable()")
    + """

class Unprintable:
    def __repr__(self):
        raise MemoryError
"""
)


def run_greedy(
    folder: Path, text: str, workers: str, *options: str
) -> subprocess.CompletedProcess[str]:
    (folder / "test_greedy.py").write_text(text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "conftest", "test_greedy.py"]
        + ["-n", workers, "--max-worker-restart=0", *options],
        cwd=folder,
        env=os.environ | {"PYTHONPATH": str(Path(__file__).parent), "PYTEST_MEMORY_CAP_MB": "300"},
        capture_output=True,
        text=True,
        timeout=50,
    )


@pytest.mark.parametrize(("workers", "code"), [("0", 99), ("1", 1)])
def test_the_memory_cap_ends_the_run_and_names_the_test(
    tmp_path: Path, workers: str, code: int
) -> None:
    """An xdist worker prints the message too, and the run then fails with code 1."""
    run = run_greedy(tmp_path, GREEDY, workers)
    assert run.returncode == code, run.stdout + run.stderr
    assert "during test_greedy.py::test_greedy, over the cap of 300 MB" in run.stderr
    assert "text = 'a drawing'" in run.stderr
    assert "test_greedy.py:6 in hold" in run.stderr


def test_the_memory_cap_ends_a_run_whose_calls_cannot_be_printed(tmp_path: Path) -> None:
    run = run_greedy(tmp_path, UNPRINTABLE, "0")
    assert run.returncode == 99, run.stdout + run.stderr
    assert "during test_greedy.py::test_greedy, over the cap of 300 MB" in run.stderr
    assert "test_greedy.py:6 in hold" in run.stderr


# Hypothesis runs dozens of failing examples here to find the smallest one.
FAILING = """import pytest
from hypothesis import given, strategies


def check(number):
    held = b"x" * (20 << 20)
    {check}


@given(strategies.integers(0, 10**9))
def test_greedy(number):
    check(number)
"""
WAYS_TO_FAIL = {
    "an assert": "assert number < 1000, len(held)",
    "pytest.fail": "number < 1000 or pytest.fail(str(len(held)))",
    "an error with a cause": """try:
        assert number < 1000, len(held)
    except AssertionError as error:
        raise ValueError from error""",
}


@pytest.mark.parametrize("way", WAYS_TO_FAIL)
def test_a_failing_example_keeps_no_memory(tmp_path: Path, way: str) -> None:
    run = run_greedy(tmp_path, FAILING.format(check=WAYS_TO_FAIL[way]), "0")
    assert "FATAL" not in run.stderr
    assert run.returncode == 1, run.stdout + run.stderr
    assert "number=1000" in run.stdout


# Number 0 passes, and Hypothesis tries it while it looks for a smaller number that fails. The
# process ends there, so Hypothesis never reports the failure.
ENDING = """import os
import time
from hypothesis import given, strategies

failed = []


def end():
    {end}


@given(strategies.integers(0, 10**9))
def test_greedy(number):
    if number >= 1000:
        failed.append(number)
        raise ValueError("two\\nlines")
    if failed:
        end()
"""
WAYS_TO_END = {
    "the memory cap": ('held = b"x" * (400 << 20); time.sleep(60)', 99),
    "a kill": ("os._exit(7)", 7),
}


@pytest.mark.parametrize("workers", ["0", "1"])
@pytest.mark.parametrize("way", WAYS_TO_END)
def test_a_run_that_ends_early_has_printed_the_failing_example(
    tmp_path: Path, way: str, workers: str
) -> None:
    end, code = WAYS_TO_END[way]
    run = run_greedy(tmp_path, ENDING.format(end=end), workers)
    # When an xdist worker ends, the run fails with code 1.
    assert run.returncode == (code if workers == "0" else 1), run.stdout + run.stderr
    found = re.findall(
        r"Failing example of test_greedy.py::test_greedy:\n"
        r"    number = (\d+)\n    ValueError: 'two\\nlines'\n",
        run.stderr,
    )
    assert found, run.stderr
    assert all(int(number) >= 1000 for number in found)


def test_the_log_holds_only_failing_examples_that_get_shorter(tmp_path: Path) -> None:
    run = run_greedy(tmp_path, FAILING.format(check=WAYS_TO_FAIL["an assert"]), "0")
    found = re.findall(r"    number = (\d+)\n", run.stderr)
    assert found
    assert [len(number) for number in found] == sorted({len(number) for number in found})[::-1]
    assert len(found[-1]) == len("1000")


# The process ends once both faults have failed. The shorter example fails first.
TWO_FAULTS = """import os
from hypothesis import given, settings
from helper import texts

seen = set()


@settings(database=None, derandomize=True)
@given(texts(seen))
def test_greedy(text):
    if len(seen) == 2:
        os._exit(7)
    seen.add(text)
    if text == "A":
        raise ValueError("the first fault")
    raise KeyError("the second fault")
"""
HELPERS = {
    "two faults of the test": """from hypothesis import strategies


def texts(seen):
    return strategies.sampled_from(["A", "a long drawing"])
""",
    # No call of a test file runs when the strategy fails, so that example prints no argument.
    "a fault of a strategy first": """from hypothesis import strategies


@strategies.composite
def texts(draw, seen):
    text = draw(strategies.sampled_from(["A", "a long drawing"]))
    if not seen:
        seen.add("strategy")
        raise TypeError("the strategy failed")
    return "a long drawing"
""",
}


@pytest.mark.parametrize("way", HELPERS)
def test_a_short_example_of_one_fault_hides_no_longer_example_of_another(
    tmp_path: Path, way: str
) -> None:
    (tmp_path / "helper.py").write_text(HELPERS[way], encoding="utf-8")
    run = run_greedy(tmp_path, TWO_FAULTS, "0")
    assert run.returncode == 7, run.stdout + run.stderr
    first = {
        "two faults of the test": "    text = 'A'\n    ValueError: 'the first fault'\n",
        "a fault of a strategy first": "test_greedy:\n    TypeError: 'the strategy failed'\n",
    }[way]
    second = "    text = 'a long drawing'\n    KeyError: \"'the second fault'\"\n"
    assert first in run.stderr
    assert second in run.stderr


# Only a failing example runs the line that raises, so the `explain` phase would name that line.
EXPLAINED = """from hypothesis import given, strategies


@given(strategies.integers(0, 10**9))
def test_greedy(number):
    if number >= 1000:
        limit = 1000
        raise ValueError(limit)
"""


@pytest.mark.parametrize("options", [(), ("--hypothesis-profile=nightly",)], ids=["", "nightly"])
def test_hypothesis_keeps_no_trace_of_each_example(
    tmp_path: Path, options: tuple[str, ...]
) -> None:
    run = run_greedy(tmp_path, EXPLAINED, "0", *options)
    assert "number=1000" in run.stdout, run.stdout + run.stderr
    assert "Explanation:" not in run.stdout
