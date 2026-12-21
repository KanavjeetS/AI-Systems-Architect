from __future__ import annotations

import pytest

from synapse_x.runlog import RunLog


def test_runlog_is_bounded_and_newest_first() -> None:
    # Regression: the old log store grew without limit for the life of the process.
    log = RunLog(max_entries=3)
    for i in range(5):
        log.record("agent", f"e{i}")
    assert len(log) == 3
    assert [e.event for e in log.query()] == ["e4", "e3", "e2"]


def test_runlog_filters() -> None:
    log = RunLog()
    log.record("a", "x", level="info")
    log.record("b", "y", level="error", data={"k": 1})
    assert [e.event for e in log.query(agent="b")] == ["y"]
    assert [e.event for e in log.query(level="info")] == ["x"]
    assert len(log.query(limit=1)) == 1


def test_runlog_rejects_bad_limits() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        RunLog(max_entries=0)
    with pytest.raises(ValueError, match="limit"):
        RunLog().query(limit=0)
