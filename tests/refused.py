"""Find the one finding that the recorder gave for a statement it left out (#163, #230).

A mistake such as an unknown name does not stop the run. The recorder
reports it, leaves the statement out, and goes on. `refused()` takes the
result of a record or a build and returns that finding. It fails when there
is none, or more than one, so a test that reads it also checks that the
mistake gave no knock-on finding of the same kind.
"""

from __future__ import annotations

from typing import Any

from ferrule import Finding

# The codes that the recorder gives when it leaves a statement out.
CODES = frozenset(
    {
        "unknown-part",
        "unknown-pin",
        "option-value",
        "outside-location",
        "wire-outside-power",
        "strip-item",
    }
)


def findings_of(result: Any) -> list[Finding]:
    """Return the findings of a project, a built project, or a tuple that holds one."""
    if isinstance(result, tuple):
        (found,) = [item for item in result if hasattr(item, "findings")]
        return list(found.findings)
    return list(result.findings)


def refused(result: Any) -> Finding:
    """Return the one finding in *result* whose code is one that the recorder gives."""
    hits = [f for f in findings_of(result) if f.code in CODES]
    assert len(hits) == 1, [str(f) for f in hits]
    return hits[0]
