"""Lay out many seeded drawings and count the ones that the layout draws wrong.

`tests/test_shapes.py` lays out the first 150 seeds on every test run. This
script runs as many as you ask for, and prints the seeds that fail with the
first line of each failure. A seed that `CANNOT_SEEDS` lists is printed
with its known cause:

    uv run python devtools/fuzz_layout.py 1500
    uv run python devtools/fuzz_layout.py 1500 --first 150
"""

import argparse
import collections
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from random_shapes import random_drawing  # noqa: E402
from test_shapes import CANNOT_SEEDS, check  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("count", type=int, help="how many seeds to run")
    parser.add_argument("--first", type=int, default=0, help="the first seed")
    args = parser.parse_args()
    failed: dict[str, list[int]] = collections.defaultdict(list)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.py"
        for seed in range(args.first, args.first + args.count):
            path.write_text(random_drawing(seed), encoding="utf-8")
            try:
                check(path)
            except (AssertionError, RecursionError) as error:
                kind = type(error).__name__
                failed[kind].append(seed)
                text = str(error).splitlines()[0][:150] if str(error) else ""
                known = f" (known: {CANNOT_SEEDS[seed]})" if seed in CANNOT_SEEDS else ""
                print(f"seed {seed}: {kind}: {text}{known}")
    total = sum(len(seeds) for seeds in failed.values())
    print(f"{args.count} drawings, {total} failed")
    for kind, seeds in sorted(failed.items()):
        print(f"{kind}: {len(seeds)}: {seeds}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
