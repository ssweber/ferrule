"""The memory cap of the test run, in tests/conftest.py."""

import os
import subprocess
import sys
from pathlib import Path

GREEDY = """import time


def test_greedy():
    held = b"x" * (400 << 20)
    time.sleep(60)
    assert held
"""


def test_the_memory_cap_ends_the_run_and_names_the_test(tmp_path: Path) -> None:
    (tmp_path / "test_greedy.py").write_text(GREEDY, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "conftest", "test_greedy.py"],
        cwd=tmp_path,
        env=os.environ | {"PYTHONPATH": str(Path(__file__).parent), "PYTEST_MEMORY_CAP_MB": "300"},
        capture_output=True,
        text=True,
        timeout=50,
    )
    assert run.returncode == 99, run.stdout + run.stderr
    assert "during test_greedy.py::test_greedy, over the cap of 300 MB" in run.stderr
