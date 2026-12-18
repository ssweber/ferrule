import pytest
from hypothesis import settings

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
