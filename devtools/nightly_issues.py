"""Open an issue for each test function that failed in the nightly Hypothesis run.

The nightly run (.github/workflows/nightly.yml) writes a JUnit report. This script groups its
failures by test function, so every failing case of one parametrized test shares an issue.
For each test function with a failing case, it opens an issue labeled `nightly`, titled by
the function, and the body lists the id of each failing case. If an issue with that title is
open, it comments on it instead, so a fault that fails every night stays one issue. Whoever
fixes the fault adds the failing example as a regression case, and the fix's pull request
closes the issue.

Usage, from the repo root: python devtools/nightly_issues.py REPORT
Needs the `gh` CLI with a token that may write issues (GH_TOKEN).
"""

import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

LABEL = "nightly"
# A broken main fails many tests at once. One issue each for the first few is enough.
MOST = 5
# GitHub refuses an issue body or a comment over 65536 characters. No one has checked whether
# it counts a character that is not ASCII as one, so the body stays well under that limit. The
# body keeps the end of the output, where Hypothesis prints the falsifying example, and cuts
# the rest.
LIMIT = 60_000
# If the rest of the body leaves less room than this for the output, the issue gets a short
# body that sends the reader to the run.
LEAST = 2_000
# The body lists the ids of this many failing cases of one test, and counts the others.
IDS = 100
# GitHub refuses a title over 256 characters. The body holds the full test id.
TITLE = 256


@dataclass(frozen=True)
class Failure:
    """One failing case: its pytest node id and the output that the report holds for it."""

    test: str
    text: str

    @property
    def function(self) -> str:
        """The node id of the test function, such as `tests/test_x.py::test_y`."""
        # A path, a class or a function name has no "[", so the first one starts the case id.
        return self.test.split("[", 1)[0]

    @property
    def case(self) -> str | None:
        """The id of the case, such as `ansi-terminal-1-left`, or None for a test with no parameters."""
        _, bracket, rest = self.test.partition("[")
        return rest.removesuffix("]") if bracket else None


def node_id(classname: str, name: str) -> str:
    """Turn JUnit's `tests.test_grid.TestX` and `test_y` into `tests/test_grid.py::TestX::test_y`."""
    if not classname:
        return name
    parts = classname.split(".")
    for cut in range(len(parts), 0, -1):
        module = Path(*parts[:cut]).with_suffix(".py")
        if module.exists():
            return "::".join([module.as_posix(), *parts[cut:], name])
    return f"{classname}::{name}"


def failures(report: Path) -> list[Failure]:
    """Return each failing case of the JUnit report at *report*, in the report's order."""
    found: dict[str, Failure] = {}
    for case in ET.parse(report).iter("testcase"):
        for bad in (*case.findall("failure"), *case.findall("error")):
            test = node_id(case.get("classname", ""), case.get("name", ""))
            # A test that fails and then errors in teardown is one failure.
            found.setdefault(test, Failure(test, bad.text or bad.get("message", "")))
    return list(found.values())


def grouped(found: Sequence[Failure]) -> dict[str, list[Failure]]:
    """Return the cases of *found* by test function, in the order of each function's first case."""
    groups: dict[str, list[Failure]] = {}
    for failure in found:
        groups.setdefault(failure.function, []).append(failure)
    return groups


def run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run}" if repo and run else "(no run link)"


def body(function: str, cases: Sequence[Failure], others: int) -> str:
    """Return the text of the issue for test *function*, whose failing cases are *cases*.

    *others* counts the test functions that failed and got no issue. The
    text shows how to reproduce the first case, and its output.
    """
    first = cases[0]
    if first.case is None:
        lines = [f"The nightly Hypothesis run failed `{function}`.", ""]
    else:
        count = f"{len(cases)} case" if len(cases) == 1 else f"{len(cases)} cases"
        lines = [f"The nightly Hypothesis run failed {count} of `{function}`:", ""]
        lines += [f"- `{each.case}`" for each in cases[:IDS]]
        if len(cases) > IDS:
            lines.append(f"- {len(cases) - IDS} more. The run lists them.")
        lines.append("")
    blobs = re.findall(r"@reproduce_failure\([^)]*\)", first.text)
    which = "the test" if first.case is None else "the first case"
    if blobs:
        lines += [
            f"To reproduce {which}, add this decorator to the test, then run the command:",
            "",
            "```python",
            blobs[-1],
            "```",
            "",
        ]
    else:
        lines += [
            "Hypothesis printed no `@reproduce_failure` line. The output below shows the failure."
            " If it only says that a worker crashed, look for `Failing example of` in the log of"
            " the run.",
            "",
            f"To run {which}:",
            "",
        ]
    lines += [
        "```",
        f'uv run pytest -m hypothesis "{first.test}"',
        "```",
        "",
        f"Run: {run_url()}",
    ]
    if others:
        lines += ["", f"{others} other tests failed and got no issue. The run lists them."]
    summary = "Output" if first.case is None else f"Output of `{first.case}`"
    lines += ["", f"<details><summary>{summary}</summary>", "", "~~~~"]
    head = "\n".join(lines) + "\n"
    tail = "\n~~~~\n\n</details>"
    room = LIMIT - len(head) - len(tail)
    if room < LEAST:
        return short(function, cases, others)
    if len(first.text) > room:
        text = "…\n" + first.text[len(first.text) - (room - len("…\n")) :]
    else:
        text = first.text
    return head + text + tail


def short(function: str, cases: Sequence[Failure], others: int) -> str:
    """Return a short text of the issue for test *function*, for when `body()` would be too long.

    It names the test and the run, and counts the failing cases.
    """
    name = function if len(function) <= TITLE else function[: TITLE - 1] + "…"
    count = f"{len(cases)} case" if len(cases) == 1 else f"{len(cases)} cases"
    lines = [
        f"The nightly Hypothesis run failed {count} of `{name}`.",
        "",
        "The rest of the report is too long for an issue. The run lists the ids of the cases,"
        " the `@reproduce_failure` line and the output.",
        "",
        f"Run: {run_url()}",
    ]
    if others:
        lines += ["", f"{others} other tests failed and got no issue. The run lists them."]
    return "\n".join(lines)


def gh(*args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        ["gh", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return done.stdout


def open_issue(title: str) -> str | None:
    listed = json.loads(
        gh("issue", "list", "--label", LABEL, "--state", "open", "--limit", "200",
           "--json", "number,title")
    )  # fmt: skip
    for issue in listed:
        if issue["title"] == title:
            return str(issue["number"])
    return None


def report(title: str, text: str) -> bool:
    title = title if len(title) <= TITLE else title[: TITLE - 1] + "…"
    try:
        number = open_issue(title)
        if number:
            gh("issue", "comment", number, "--body-file", "-", stdin=text)
            print(f"commented on #{number}: {title}")
        else:
            made = gh("issue", "create", "--title", title, "--label", LABEL, "--body-file", "-",
                      stdin=text)  # fmt: skip
            print(f"opened {made.strip()}: {title}")
    except subprocess.CalledProcessError as error:
        print(f"gh failed for {title!r}: {error.stderr}", file=sys.stderr)
        return False
    return True


def main() -> int:
    path = Path(sys.argv[1])
    if not path.exists():
        ok = report(
            "nightly: the Hypothesis run wrote no report",
            f"The nightly run stopped before pytest wrote its report.\n\nRun: {run_url()}",
        )
        return 0 if ok else 1
    found = failures(path)
    if not found:
        ok = report(
            "nightly: the Hypothesis run failed, but its report lists no failing test",
            f"pytest failed, but its report lists no failing test.\n\nRun: {run_url()}",
        )
        return 0 if ok else 1
    groups = list(grouped(found).items())
    others = max(0, len(groups) - MOST)
    done = [
        report(f"nightly: {function} fails", body(function, cases, others))
        for function, cases in groups[:MOST]
    ]
    print(f"{len(found)} failing cases of {len(groups)} tests")
    return 0 if all(done) else 1


if __name__ == "__main__":
    sys.exit(main())
