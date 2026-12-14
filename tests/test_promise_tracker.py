"""Tests for Promise Tracker. Run: python tests/test_promise_tracker.py"""

import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import RozanaCore
from automations.promise_tracker.service import (
    PromiseTracker, detect_promise, followup_draft)

TODAY = date(2026, 12, 14)


def make_tracker() -> PromiseTracker:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    return PromiseTracker(tmp.name)


def test_detect_english_and_bangla():
    now = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
    en = detect_promise("I will send the report tomorrow", person="Karim", now=now)
    assert en and en["due_at"].startswith("2026-12-15") and en["person"] == "Karim"
    bn = detect_promise("আমি আগামীকাল পাঠিয়ে দেবো", now=now)
    assert bn and bn["due_at"].startswith("2026-12-15")
    assert detect_promise("Lunch at 1 PM?", now=now) is None


def test_status_overdue_due_soon_done():
    tracker = make_tracker()
    overdue = tracker.add_promise("A", "Old promise",
                                  (TODAY - timedelta(days=1)).isoformat())
    soon = tracker.add_promise("B", "Soon promise",
                               (TODAY + timedelta(days=1)).isoformat())
    later = tracker.add_promise("C", "Later promise",
                                (TODAY + timedelta(days=10)).isoformat())
    by_id = {p["id"]: p for p in tracker.list_promises(today=TODAY)}
    assert by_id[overdue["id"]]["computed_status"] == "overdue"
    assert by_id[soon["id"]]["computed_status"] == "due_soon"
    assert by_id[later["id"]]["computed_status"] == "open"
    tracker.complete(soon["id"])
    assert tracker.get_promise(soon["id"], today=TODAY)["computed_status"] == "done"


def test_reminders_and_stats():
    tracker = make_tracker()
    tracker.add_promise("A", "Overdue one", (TODAY - timedelta(days=2)).isoformat())
    done = tracker.add_promise("B", "Kept one", TODAY.isoformat())
    tracker.complete(done["id"])
    reminders = tracker.reminders(today=TODAY)
    assert len(reminders) == 1 and reminders[0]["computed_status"] == "overdue"
    stats = tracker.stats(today=TODAY)
    assert stats["done"] == 1 and stats["overdue"] == 1
    assert stats["kept_rate"] == 0.5


def test_propose_from_text_goes_to_approval_inbox():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    core = RozanaCore(tmp.name)
    tracker = PromiseTracker(tmp.name)
    result = tracker.propose_from_text(core, "I will call you tomorrow", person="Mother")
    proposal = result["proposal"]
    assert proposal["status"] == "pending"
    core.decide_proposal(proposal["id"], approve=True)
    promises = tracker.list_promises(today=TODAY)
    assert len(promises) == 1 and promises[0]["person"] == "Mother"


def test_followup_draft_both_languages():
    record = {"person": "Karim", "promise": "Send the report",
              "due_at": "2026-12-15"}
    en = followup_draft(record, "en")
    bn = followup_draft(record, "bn")
    assert "Karim" in en and "Send the report" in en
    assert "Karim" in bn and "Send the report" in bn


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All promise tracker tests passed.")
