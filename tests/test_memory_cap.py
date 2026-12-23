"""The memory cap of the test run, in tests/conftest.py."""

import os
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


def run_greedy(folder: Path, text: str, workers: str) -> subprocess.CompletedProcess[str]:
    (folder / "test_greedy.py").write_text(text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "conftest", "test_greedy.py"]
        + ["-n", workers, "--max-worker-restart=0"],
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
