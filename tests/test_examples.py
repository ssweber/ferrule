"""Placeholder tests until milestone 1. The examples must stay valid Python."""

import pathlib
import py_compile

import pytest

EXAMPLES = pathlib.Path(__file__).parent.parent / "examples"


@pytest.mark.skipif(not EXAMPLES.exists(), reason="examples/ is not in the sdist")
def test_examples_are_valid_python():
    files = list(EXAMPLES.rglob("*.py"))
    assert files
    for f in files:
        py_compile.compile(str(f), doraise=True)
