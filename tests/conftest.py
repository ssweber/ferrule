import os
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from types import FrameType

import psutil
import pytest
from hypothesis import Phase, settings
from hypothesis.core import StateForActualGivenExecution
from hypothesis.internal.conjecture.data import ConjectureData
from hypothesis.internal.escalation import InterestingOrigin

# The most memory that one pytest process may use. Each xdist worker is a process of its own.
# A run of 6 workers peaks near 2.5 GB in all, so a process at this cap has run away. The bob
# runner's cap covers the whole run and names no test, so this one is low enough to act first.
MEMORY_CAP_MB = int(os.environ.get("PYTEST_MEMORY_CAP_MB", "2048"))
_running = "<between tests>"
# A copy of the real stderr, which pytest_configure() makes.
_stderr = 2
# The length of the shortest failing example that _report() printed, for each test and fault.
_shortest: dict[tuple[str, InterestingOrigin | None], int] = {}


def pytest_configure() -> None:
    """Start the thread that ends this process when it uses more than MEMORY_CAP_MB."""
    # pytest captures stderr while a test runs, and os._exit() drops what it captured. The
    # capture is off here, so this is a copy of the real stderr. It is not always descriptor 2:
    # on Windows, an xdist worker starts with 2 on the null device.
    global _stderr
    _stderr = os.dup(sys.stderr.fileno())
    threading.Thread(target=_watch_memory, args=(_stderr, time.sleep), daemon=True).start()


def _in_test_file(frame: FrameType) -> bool:
    return os.path.basename(frame.f_code.co_filename).startswith("test_")


def _arguments(frame: FrameType) -> Iterator[str]:
    """Yield a line for each argument of the call that *frame* runs."""
    code = frame.f_code
    for name in code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]:
        yield f"    {name} = {repr(frame.f_locals.get(name))[:20_000]}\n"


def _report(error: BaseException, origin: InterestingOrigin | None) -> None:
    """Print the example that failed with *error*, if it is the shortest so far for its fault.

    *origin* names the fault: the type of the error and the line that raised it. Hypothesis looks
    for the smallest example of each fault, so a test with two faults prints examples of both.

    Hypothesis prints a failing example only when it has finished looking for a smaller one. If
    the process ends before that, at the memory cap or at the time limit of a job, only these
    lines name the example. They go to the log at once, so they are there however the process
    ends. Each argument is one line, and most of the examples are not shorter than the last one
    printed, so the log stays short.
    """
    frames = (frame for frame, _ in traceback.walk_tb(error.__traceback__))
    # The outermost call in a test file is the function that `given` decorates.
    test = next(filter(_in_test_file, frames), None)
    example = "".join(_arguments(test)) if test else ""
    if len(example) >= _shortest.get((_running, origin), sys.maxsize):
        return
    _shortest[_running, origin] = len(example)
    # The repr of the message is one line, whatever the message holds.
    message = f"{type(error).__name__}: {str(error)!r}"[:2_000]
    lines = f"\nFailing example of {_running}:\n{example}    {message}\n"
    os.write(_stderr, lines.encode(errors="backslashreplace"))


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
    """Run one example. If it fails, print it and drop its variables.

    Hypothesis keeps the error of every failing example while it looks for a smaller one. The
    error keeps the variables of the test's functions, such as the built project. Several hundred
    examples then reach the memory cap. Hypothesis has no setting for this. It runs the smallest
    example once more for the report, and not through here, so the report still has its variables.
    """
    try:
        _run_example(self, data)
    finally:
        if data.expected_exception is not None:
            _report(data.expected_exception, data.interesting_origin)
        _drop_variables(data.expected_exception)


StateForActualGivenExecution._execute_once_for_engine = _run_and_drop


def _calls(frame: FrameType) -> Iterator[str]:
    """Yield the calls that end in *frame*, with the arguments of those in a test file.

    The drawing of a Hypothesis test is one of the arguments, or the seed that makes it. It is the
    drawing that runs, and it may be clean. _report() has printed the one that failed, if any did.
    """
    yield "The calls that run, the innermost first. If an example failed before this, its lines "
    yield "are above.\n"
    for call, line in traceback.walk_stack(frame):
        code = call.f_code
        yield f"  {code.co_filename}:{line} in {code.co_name}\n"
        if _in_test_file(call):
            yield from _arguments(call)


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


# In its `explain` phase, Hypothesis looks for the lines that only failing examples run. From the
# first failure on, it keeps every step from line to line of every example, about 2.6 MB for a
# drawing. That reaches the memory cap after some 700 examples, and each example takes 4 times as
# long. `--hypothesis-explain` turns the phase on again for one run. This changes the profile that
# is loaded, and the profiles registered below it inherit the change.
settings.register_profile(
    settings.get_current_profile_name(),
    settings(),
    phases=[phase for phase in Phase if phase is not Phase.explain],
)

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
