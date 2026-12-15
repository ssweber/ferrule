"""Open an issue for each test that failed in the nightly Hypothesis run.

The nightly run (.github/workflows/nightly.yml) writes a JUnit report. For each failing test,
this opens an issue labelled `nightly`, titled by the test and the kind of error. A failure
whose title already has an open issue gets a comment on that issue instead, so a fault that
fails every night stays one issue. A person closes the issue, by the PR that fixes it.

Usage: python devtools/nightly_issues.py REPORT SEED
Needs the `gh` CLI with a token that may write issues (GH_TOKEN).
"""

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


@dataclass(frozen=True)
class Failure:
    test: str
    kind: str
    text: str


def node_id(classname: str, name: str) -> str:
    """Turn JUnit's `tests.test_grid.TestX` and `test_y` into `tests/test_grid.py::TestX::test_y`."""
    parts = classname.split(".")
    for cut in range(len(parts), 0, -1):
        module = Path(*parts[:cut]).with_suffix(".py")
        if module.exists():
            return "::".join([module.as_posix(), *parts[cut:], name])
    return "::".join([classname, name]) if classname else name


def failures(report: Path) -> list[Failure]:
    found = []
    for case in ET.parse(report).iter("testcase"):
        for bad in (*case.findall("failure"), *case.findall("error")):
            test = node_id(case.get("classname", ""), case.get("name", ""))
            message = bad.get("message", "")
            match = re.match(r"\s*([A-Za-z_][\w.]*)(?::|$)", message)
            kind = match.group(1) if match else bad.tag
            found.append(Failure(test, kind, bad.text or message))
    return found


def run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run}" if repo and run else "(no run link)"


def body(failure: Failure, seed: str, others: int) -> str:
    text = failure.text if len(failure.text) <= KEEP else "…\n" + failure.text[-KEEP:]
    lines = [
        f"The nightly Hypothesis run with seed `{seed}` failed `{failure.test}`.",
        "",
        "Reproduce it:",
        "",
        "```",
        f'uv run pytest -m hypothesis "{failure.test}" --hypothesis-seed={seed}',
        "```",
        "",
        f"Run: {run_url()}",
    ]
    if others:
        lines += ["", f"{others} other failing tests got no issue of their own; see the run."]
    lines += ["", "<details><summary>Output</summary>", "", "~~~~", text, "~~~~", "", "</details>"]
    return "\n".join(lines)


def gh(*args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        ["gh", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return done.stdout


def open_issue(title: str) -> str | None:
    listed = gh(
        "issue", "list", "--label", LABEL, "--state", "open", "--limit", "200",
        "--json", "number,title", "--jq", ".[] | [.number, .title] | @tsv",
    )  # fmt: skip
    for line in listed.splitlines():
        number, _, name = line.partition("\t")
        if name == title:
            return number
    return None


def report(title: str, text: str) -> None:
    number = open_issue(title)
    if number:
        gh("issue", "comment", number, "--body-file", "-", stdin=text)
        print(f"commented on #{number}: {title}")
    else:
        url = gh(
            "issue", "create", "--title", title, "--label", LABEL, "--body-file", "-", stdin=text
        )
        print(f"opened {url.strip()}: {title}")


def main() -> int:
    path, seed = Path(sys.argv[1]), sys.argv[2]
    if not path.exists():
        report(
            "nightly: the Hypothesis run wrote no report",
            f"The nightly run with seed `{seed}` stopped before pytest wrote its report.\n\n"
            f"Run: {run_url()}",
        )
        return 0
    found = failures(path)
    others = max(0, len(found) - MOST)
    for failure in found[:MOST]:
        report(f"nightly: {failure.test} fails with {failure.kind}", body(failure, seed, others))
    print(f"{len(found)} failing tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
