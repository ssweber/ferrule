"""Open an issue for each test that failed in the nightly Hypothesis run.

The nightly run (.github/workflows/nightly.yml) writes a JUnit report. For each failing test,
this opens an issue labelled `nightly`, titled by the test. If an issue with that title is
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
from dataclasses import dataclass
from pathlib import Path

LABEL = "nightly"
# A broken main fails many tests at once. One issue each for the first few is enough.
MOST = 5
# GitHub refuses an issue body over 65536 characters. Keep the end of the output, where
# Hypothesis prints the falsifying example.
KEEP = 50_000
# GitHub refuses a title over 256 characters. The body holds the full test id.
TITLE = 256


@dataclass(frozen=True)
class Failure:
    test: str
    text: str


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
    found: dict[str, Failure] = {}
    for case in ET.parse(report).iter("testcase"):
        for bad in (*case.findall("failure"), *case.findall("error")):
            test = node_id(case.get("classname", ""), case.get("name", ""))
            # A test that fails and then errors in teardown is one failure.
            found.setdefault(test, Failure(test, bad.text or bad.get("message", "")))
    return list(found.values())


def run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run}" if repo and run else "(no run link)"


def body(failure: Failure, others: int) -> str:
    text = failure.text if len(failure.text) <= KEEP else "…\n" + failure.text[-KEEP:]
    blobs = re.findall(r"@reproduce_failure\([^)]*\)", failure.text)
    lines = [f"The nightly Hypothesis run failed `{failure.test}`.", ""]
    if blobs:
        lines += [
            "To reproduce it, add this decorator to the test, then run the command:",
            "",
            "```python",
            blobs[-1],
            "```",
            "",
        ]
    else:
        lines += [
            "Hypothesis printed no `@reproduce_failure` line. The output below shows the failure.",
            "",
        ]
    lines += [
        "```",
        f'uv run pytest -m hypothesis "{failure.test}"',
        "```",
        "",
        f"Run: {run_url()}",
    ]
    if others:
        lines += ["", f"{others} other tests failed and got no issue. The run lists them."]
    lines += ["", "<details><summary>Output</summary>", "", "~~~~", text, "~~~~", "", "</details>"]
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
    others = max(0, len(found) - MOST)
    done = [report(f"nightly: {each.test} fails", body(each, others)) for each in found[:MOST]]
    print(f"{len(found)} failing tests")
    return 0 if all(done) else 1


if __name__ == "__main__":
    sys.exit(main())
