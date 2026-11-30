"""Capture collection, lifecycle phases, and Python source frames in the sandbox."""

import json
from pathlib import Path

import pytest


REPORT = {"collected": [], "collection_errors": [], "phases": []}


def pytest_collectreport(report):
    if report.failed:
        REPORT["collection_errors"].append({"node_id": report.nodeid, "message": report.longreprtext})


def pytest_collection_finish(session):
    REPORT["collected"] = [item.nodeid for item in session.items]


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    phase = yield
    record = {"node_id": item.nodeid, "phase": phase.when, "outcome": phase.outcome}
    if call.excinfo is not None:
        record["exception"] = call.excinfo.typename
        record["message"] = str(call.excinfo.value)[:800]
        record["frames"] = [
            {
                "path": Path(entry.path).as_posix(),
                "line": entry.lineno + 1,
                "function": entry.name,
                "source": str(entry.statement).strip()[:600],
            }
            for entry in call.excinfo.traceback
        ]
    REPORT["phases"].append(record)
    return phase


def pytest_sessionfinish(session, exitstatus):
    REPORT["exit_code"] = int(exitstatus)
    Path("/workspace/test_run/pytest-report.json").write_text(
        json.dumps(REPORT, ensure_ascii=False), encoding="utf-8"
    )
