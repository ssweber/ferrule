import os
import sys
import threading
import time
from collections.abc import Callable, Iterator

import psutil
import pytest
from hypothesis import settings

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


def _watch_memory(stderr: int, sleep: Callable[[float], None]) -> None:
    process = psutil.Process()
    while True:
        used = process.memory_info().rss >> 20
        if used > MEMORY_CAP_MB:
            message = (
                f"\nFATAL: pytest used {used} MB during {_running}, over the cap of "
                f"{MEMORY_CAP_MB} MB. Set PYTEST_MEMORY_CAP_MB to change the cap.\n"
            )
            os.write(stderr, message.encode())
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
