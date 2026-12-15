from hypothesis import settings

# The nightly run (.github/workflows/nightly.yml) loads this profile with
# `--hypothesis-profile=nightly`. On GitHub, Hypothesis loads its own `ci` profile, which is
# derandomized, so every night would draw the same examples. This one draws new ones each run,
# keeps no database, and prints `@reproduce_failure` for each failure, which reproduces it on
# any machine.
settings.register_profile("nightly", derandomize=False, database=None, print_blob=True)
