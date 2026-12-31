"""Every example records with no findings, and builds with no error or warning."""

import pathlib

import pytest

import ferrule

EXAMPLES = pathlib.Path(__file__).parent.parent / "examples"
# A file of tests stands beside the drawing that it tests.
FILES = sorted(x for x in EXAMPLES.glob("*/*.py") if not x.name.startswith("test_"))


@pytest.mark.skipif(not FILES, reason="examples/ is not in the sdist")
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_example_records_without_findings(path: pathlib.Path) -> None:
    project = ferrule.record(path)
    assert [str(f) for f in project.findings] == []


@pytest.mark.skipif(not FILES, reason="examples/ is not in the sdist")
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_example_builds_without_errors_or_warnings(path: pathlib.Path) -> None:
    # Tumbler has one info finding. It says to leave out R5-8's link from 15 to 16.
    built = ferrule.build(ferrule.record(path))
    assert [str(f) for f in built.findings if f.level != "info"] == []
