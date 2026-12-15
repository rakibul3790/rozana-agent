"""Daily Brief, Voice Note Router, Inbox-to-Action tests."""
import sys, tempfile
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core import RozanaCore
from automations.daily_brief.service import build_daily_brief
from automations.gmail_purchase_renewal.service import PurchaseTracker
from automations.inbox_to_action.service import classify_email, propose_from_email
from automations.promise_tracker.service import PromiseTracker
from automations.voice_note_router.service import route_voice_text

def make():
    tmp = tempfile.mkdtemp()
    db = str(Path(tmp) / "test.db")
    return (RozanaCore(db), PromiseTracker(db),
            PurchaseTracker(db, token_file=Path(tmp) / "tokens.json"))

def test_daily_brief_aggregates():
    core, promises, tracker = make()
    today = date.today()
    core.create_task("Due today task", due_at=today.isoformat(), source="test")
    core.create_task("Old task", due_at=(today - timedelta(days=2)).isoformat(), source="test")
    promises.add_promise("Karim", "Send report", due_at=today.isoformat())
    brief = build_daily_brief(core, promises, tracker, today=today)
    assert brief["counts"]["due_today"] == 1
    assert brief["counts"]["overdue_tasks"] == 1
    assert brief["counts"]["promise_alerts"] == 1
    assert "overdue" in brief["headline"]

def test_voice_text_routes_to_proposals():
    core, _, _ = make()
    result = route_voice_text(core, "I will send the report tomorrow, promise")
    assert result["proposals"]
    assert core.list_proposals(status="pending")

def test_inbox_classify_and_propose():
    core, _, _ = make()
    assert classify_email("Invoice due tomorrow", "Please pay")["needs_action"]
    assert not classify_email("Weekly newsletter", "Unsubscribe anytime")["needs_action"]
    proposal = propose_from_email(core, "Please review the contract",
                                 "Deadline Friday", "boss@example.com")
    assert proposal and proposal["source"] == "inbox-to-action"
    assert propose_from_email(core, "Big sale 50% off", "unsubscribe") is None

if __name__ == "__main__":
    test_daily_brief_aggregates()
    test_voice_text_routes_to_proposals()
    test_inbox_classify_and_propose()
    print("next-three tests passed")
