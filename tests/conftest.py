import os
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from types import FrameType

import psutil
import pytest
from hypothesis import settings
from hypothesis.core import StateForActualGivenExecution
from hypothesis.internal.conjecture.data import ConjectureData

# The most memory that one pytest process may use. Each xdist worker is a process of its own.
# A run of 6 workers peaks near 2.5 GB in all, so a process at this cap has run away. The bob
# runner's cap covers the whole run and names no test, so this one is low enough to act first.
MEMORY_CAP_MB = int(os.environ.get("PYTEST_MEMORY_CAP_MB", "2048"))
_running = "<between tests>"


def pytest_configure() -> None:
    """Start the thread that ends this process when it uses more than MEMORY_CAP_MB."""
    # pytest captures stderr while a test runs, and os._exit() drops what it captured. The
    # capture is off here, so this is a copy of the real stderr. It is not always descriptor 2:
    # on Windows, an xdist worker starts with 2 on the null device.
    stderr = os.dup(sys.stderr.fileno())
    threading.Thread(target=_watch_memory, args=(stderr, time.sleep), daemon=True).start()


def _drop_variables(error: BaseException | None) -> None:
    """Empty the frames of *error*, and of the errors that it comes from or groups."""
    todo, seen = [error], set[int]()
    while todo:
        error = todo.pop()
        if error is None or id(error) in seen:
            continue
        seen.add(id(error))
        traceback.clear_frames(error.__traceback__)
        for frame, _ in traceback.walk_tb(error.__traceback__):
            # Before Python 3.13, a frame that pytest read keeps its variables in a dict of its
            # own. Reading them again empties that dict.
            _ = frame.f_locals
        todo += [error.__cause__, error.__context__, *getattr(error, "exceptions", ())]


_run_example = StateForActualGivenExecution._execute_once_for_engine


def _run_and_drop(self: StateForActualGivenExecution, data: ConjectureData) -> None:
    """Run one example, and drop its variables if it fails.

    Hypothesis keeps the error of every failing example while it looks for a smaller one. The
    error keeps the variables of the test's functions, such as the built project. Several hundred
    examples then reach the memory cap, and the log names no failure. Hypothesis has no setting
    for this. It runs the smallest example once more for the report, and not through here, so
    the report still has its variables.
    """
    try:
        _run_example(self, data)
    finally:
        _drop_variables(data.expected_exception)


StateForActualGivenExecution._execute_once_for_engine = _run_and_drop


def _calls(frame: FrameType) -> Iterator[str]:
    """Yield the calls that end in *frame*, with the arguments of those in a test file.

    The drawing of a Hypothesis test is one of the arguments, or the seed that makes it. No log has
    it, because the process ends before Hypothesis can print it.
    """
    yield "The calls, the innermost first:\n"
    for call, line in traceback.walk_stack(frame):
        code = call.f_code
        yield f"  {code.co_filename}:{line} in {code.co_name}\n"
        if os.path.basename(code.co_filename).startswith("test_"):
            for name in code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]:
                yield f"    {name} = {repr(call.f_locals.get(name))[:20_000]}\n"


def _watch_memory(stderr: int, sleep: Callable[[float], None]) -> None:
    process = psutil.Process()
    while True:
        used = process.memory_info().rss >> 20
        if used > MEMORY_CAP_MB:
            message = (
                f"\nFATAL: pytest used {used} MB during {_running}, over the cap of "
                f"{MEMORY_CAP_MB} MB. Set PYTEST_MEMORY_CAP_MB to change the cap.\n"
            )
            # The process ends even when the calls can't be printed, such as with no memory left.
            try:
                os.write(stderr, message.encode())
                for line in _calls(sys._current_frames()[threading.main_thread().ident or 0]):
                    os.write(stderr, line.encode(errors="backslashreplace"))
            finally:
                os._exit(99)
        sleep(0.5)


@pytest.fixture(autouse=True)
def _name_the_running_test(request: pytest.FixtureRequest) -> Iterator[None]:
    """Record the test that runs, for the message of the memory cap."""
    global _running
    _running = request.node.nodeid
    yield
    _running = "<between tests>"


# The nightly run (.github/workflows/nightly.yml) loads this profile with
# `--hypothesis-profile=nightly`. On GitHub, Hypothesis loads its own `ci` profile, which is
# derandomized, so every night would draw the same examples. This one draws new ones each run,
# keeps no database, and prints `@reproduce_failure` for each failure, which reproduces it on
# any machine.
settings.register_profile("nightly", derandomize=False, database=None, print_blob=True)


@pytest.fixture(scope="session", autouse=True)
def _repository_root(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Make the base folder of every `tmp_path` look like the root of a repository.

    `ferrule.config.preset()` stops its search at the first folder that holds
    `.git`. On CI, `tmp_path` is not under the home folder, so without this the
    search would go on to the root of the drive, and a stray ferrule.toml there
    would change what a test sees.
    """
    (tmp_path_factory.getbasetemp() / ".git").mkdir(exist_ok=True)
