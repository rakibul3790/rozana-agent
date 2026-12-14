"""Tests for the Rozana core loop. Run: python -m pytest tests/ -q
(or plain: python tests/test_core.py)"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import RozanaCore


def make_core() -> RozanaCore:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    return RozanaCore(tmp.name)


def test_proposal_approve_creates_task():
    core = make_core()
    p = core.create_proposal(
        tool="screenshot_to_task",
        title="Send the report",
        payload={"kind": "task", "title": "Send the report"},
        source="test",
    )
    assert p["status"] == "pending"
    decided = core.decide_proposal(p["id"], approve=True)
    assert decided["status"] == "approved"
    tasks = core.list_tasks()
    assert len(tasks) == 1 and tasks[0]["title"] == "Send the report"


def test_proposal_reject_creates_nothing():
    core = make_core()
    p = core.create_proposal(tool="x", title="Nope", payload={"kind": "task", "title": "Nope"})
    core.decide_proposal(p["id"], approve=False)
    assert core.list_tasks() == []


def test_double_decide_is_rejected():
    core = make_core()
    p = core.create_proposal(tool="x", title="Once")
    core.decide_proposal(p["id"], approve=True)
    try:
        core.decide_proposal(p["id"], approve=True)
    except ValueError:
        pass
    else:
        raise AssertionError("second decision should fail")


def test_promise_payload_and_log():
    core = make_core()
    p = core.create_proposal(
        tool="promise_tracker",
        title="Promise: call on Friday",
        payload={"kind": "promise", "person": "Mother", "promise": "Call on Friday"},
        risk="green",
    )
    core.decide_proposal(p["id"], approve=True)
    promises = core.list_promises()
    assert len(promises) == 1 and promises[0]["person"] == "Mother"
    events = [row["event"] for row in core.list_log()]
    assert "proposal_created" in events and "proposal_approved" in events


def test_settings_only_allow_safe_keys():
    core = make_core()
    updated = core.update_settings({"language": "bn"})
    assert updated["language"] == "bn"
    try:
        core.update_settings({"api_key": "secret"})
    except ValueError:
        pass
    else:
        raise AssertionError("secret settings must be refused")


def test_demo_seed():
    core = make_core()
    seeded = core.seed_demo()
    assert len(seeded) == 3
    assert len(core.list_proposals(status="pending")) == 3


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All core tests passed.")
