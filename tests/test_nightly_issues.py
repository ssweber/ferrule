"""The issues that devtools/nightly_issues.py opens for the failures of the nightly run."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from xml.sax.saxutils import escape

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "devtools" / "nightly_issues.py"

SYMBOLS = "test_upright_the_stack_stands_clear_of_the_pin_names_on_its_side"
PAGE = "test_each_reference_fits_its_stand_in_and_each_text_stays_in_the_frame"
# The failing cases of the first nightly run: 8 of one test and 4 of another.
FIRST_RUN = [
    *(
        ("tests.test_symbols", f"{SYMBOLS}[{s}-terminal-{n}-left]")
        for s in ("ansi", "iec")
        for n in (1, 2, 3, 4)
    ),
    *(
        ("tests.test_page", f"{PAGE}[{way}-page case: {name}]")
        for way in ("upright", "level")
        for name in ("a block on two sheets", "a block whose groups run over pages and sheets")
    ),
]


@pytest.fixture(scope="module")
def nightly() -> ModuleType:
    spec = importlib.util.spec_from_file_location("nightly_issues", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["nightly_issues"] = module
    spec.loader.exec_module(module)
    return module


def junit(path: Path, failed: list[tuple[str, str]], passed: int = 3) -> Path:
    """Write a JUnit report with a failure for each (classname, name) of *failed*, and return its path."""
    cases = [
        f'<testcase classname="tests.test_crossed" name="test_ok[{k}]" time="0.1"/>'
        for k in range(passed)
    ]
    cases += [
        f'<testcase classname="{escape(classname)}" name="{escape(name)}" time="0.1">'
        f'<failure message="AssertionError">output of {escape(name)}</failure></testcase>'
        for classname, name in failed
    ]
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">'
        + "".join(cases)
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return path


class Gh:
    """Stand in for the `gh` CLI: list the open issues of *titles*, and record each call."""

    def __init__(self, titles: dict[str, int]) -> None:
        self.titles = titles
        self.calls: list[tuple[tuple[str, ...], str | None]] = []

    def __call__(self, *args: str, stdin: str | None = None) -> str:
        self.calls.append((args, stdin))
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": n, "title": t} for t, n in self.titles.items()])
        if args[:2] == ("issue", "create"):
            return f"https://github.com/o/r/issues/{len(self.calls)}\n"
        return ""

    def written(self) -> list[tuple[str, str, str]]:
        """Return each issue opened or commented on: the verb, the title or number, and the body."""
        found = []
        for args, stdin in self.calls:
            if args[:2] == ("issue", "create"):
                found.append(("create", args[args.index("--title") + 1], stdin or ""))
            elif args[:2] == ("issue", "comment"):
                found.append(("comment", args[2], stdin or ""))
        return found


@pytest.fixture
def run(nightly: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Return a function that runs the script on a report of *failed*, with `gh` stood in for."""
    # `node_id()` finds the test module from the current directory, the repo root in CI.
    monkeypatch.chdir(ROOT)

    def go(failed: list[tuple[str, str]], titles: dict[str, int] | None = None) -> Gh:
        fake = Gh(titles or {})
        monkeypatch.setattr(nightly, "gh", fake)
        monkeypatch.setattr(
            sys, "argv", ["nightly_issues.py", str(junit(tmp_path / "r.xml", failed))]
        )
        assert nightly.main() == 0
        return fake

    return go


def test_each_failing_test_function_gets_one_issue_that_lists_its_cases(run) -> None:
    written = run(FIRST_RUN).written()
    assert [(verb, title) for verb, title, _ in written] == [
        ("create", f"nightly: tests/test_symbols.py::{SYMBOLS} fails"),
        ("create", f"nightly: tests/test_page.py::{PAGE} fails"),
    ]
    symbols, page = (text for _, _, text in written)
    assert "failed 8 cases of" in symbols
    for classname, name in FIRST_RUN:
        case = name.split("[", 1)[1].removesuffix("]")
        assert (f"- `{case}`" in symbols) == (classname == "tests.test_symbols")
        assert (f"- `{case}`" in page) == (classname == "tests.test_page")
    # The body shows how to run the first case, and its output.
    assert (
        f'uv run pytest -m hypothesis "tests/test_symbols.py::{SYMBOLS}[ansi-terminal-1-left]"'
        in symbols
    )
    assert f"output of {SYMBOLS}[ansi-terminal-1-left]" in symbols
    assert "other tests failed" not in symbols


def test_an_open_issue_of_the_test_gets_a_comment(run) -> None:
    written = run(FIRST_RUN, {f"nightly: tests/test_page.py::{PAGE} fails": 7}).written()
    assert [(verb, title) for verb, title, _ in written] == [
        ("create", f"nightly: tests/test_symbols.py::{SYMBOLS} fails"),
        ("comment", "7"),
    ]
    assert "failed 4 cases of" in written[1][2]


def test_a_test_with_no_parameters_names_no_case(run) -> None:
    ((_, title, text),) = run([("tests.test_crossed", "test_alone")]).written()
    assert title == "nightly: tests/test_crossed.py::test_alone fails"
    assert "The nightly Hypothesis run failed `tests/test_crossed.py::test_alone`." in text
    assert "- `" not in text
    # The report of a worker crash holds no failing example. tests/conftest.py prints it to the log.
    assert "look for `Failing example of` in the log of the run." in text


def test_only_the_first_tests_get_an_issue_and_each_counts_the_others(nightly, run) -> None:
    failed = [("tests.test_crossed", f"test_{k}[a]") for k in range(nightly.MOST + 2)]
    written = run(failed).written()
    assert len(written) == nightly.MOST
    assert all("2 other tests failed and got no issue" in text for _, _, text in written)


def test_the_body_fits_in_an_issue_with_many_cases_and_a_long_output(nightly) -> None:
    cases = [nightly.Failure(f"tests/test_x.py::test_y[{k}]", "x" * 100_000) for k in range(500)]
    text = nightly.body("tests/test_x.py::test_y", cases, 3)
    assert len(text) <= nightly.LIMIT
    assert f"- `{nightly.IDS - 1}`" in text and f"- `{nightly.IDS}`" not in text
    assert f"- {500 - nightly.IDS} more." in text
    # The output keeps its end, where Hypothesis prints the falsifying example.
    assert text.endswith("x\n~~~~\n\n</details>")


def short_body(nightly: ModuleType, cases: list, count: str) -> None:
    """Check that the body of *cases* is the short one, under the limit, and names the test and the run."""
    text = nightly.body("tests/test_x.py::test_y", cases, 2)
    assert len(text) <= nightly.LIMIT
    assert text == nightly.short("tests/test_x.py::test_y", cases, 2)
    assert f"failed {count} of `tests/test_x.py::test_y`." in text
    assert "Run: " in text and "2 other tests failed" in text


def test_a_body_with_a_long_reproduce_line_is_the_short_body(nightly) -> None:
    blob = "@reproduce_failure('6.0', b'" + "A" * 70_000 + "')"
    output = f"E   AssertionError\n{blob}\n"
    short_body(nightly, [nightly.Failure("tests/test_x.py::test_y[a]", output)], "1 case")


def test_a_body_with_many_long_ids_is_the_short_body(nightly) -> None:
    cases = [
        nightly.Failure(f"tests/test_x.py::test_y[{k:04}{'i' * 1000}]", "E") for k in range(150)
    ]
    short_body(nightly, cases, "150 cases")
