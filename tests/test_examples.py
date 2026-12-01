"""Every example records with no findings."""

import pathlib

import pytest

import ferrule

EXAMPLES = pathlib.Path(__file__).parent.parent / "examples"
FILES = sorted(EXAMPLES.glob("*/*.py")) if EXAMPLES.exists() else []


@pytest.mark.skipif(not FILES, reason="examples/ is not in the sdist")
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_example_records_without_findings(path: pathlib.Path) -> None:
    project = ferrule.record(path)
    assert [str(f) for f in project.findings] == []
