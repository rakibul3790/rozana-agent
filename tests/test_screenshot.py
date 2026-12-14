"""Tests for Screenshot-to-Task. Run: python tests/test_screenshot.py"""

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import RozanaCore
from automations.screenshot_to_task.analyzer import (
    analyze_text,
    extraction_to_proposals,
    parse_ai_json,
)

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)  # a Monday


def test_parse_ai_json_with_fences():
    ext = parse_ai_json("""```json
    {"kind":"task","title":"Send report","detail":"By tomorrow",
     "due_at":"2026-12-15T17:00:00+06:00","person":"Karim",
     "is_promise":true,"promise_text":"I will send it tomorrow",
     "extracted_text":"...","needs_clarification":false,
     "clarification_question":"","confidence":0.9}
    ```""")
    assert ext["title"] == "Send report"
    assert ext["is_promise"] is True
    assert ext["due_at"].startswith("2026-12-15")


def test_text_tomorrow_with_time():
    ext = analyze_text("Please send the report by tomorrow 5 PM", now=NOW)
    assert ext["due_at"].startswith("2026-12-15T17:00")


def test_text_bangla_promise():
    ext = analyze_text("আমি আগামীকাল রিপোর্টটা পাঠিয়ে দেবো", now=NOW)
    assert ext["is_promise"] is True
    assert ext["due_at"].startswith("2026-12-15")


def test_text_weekday_asks_clarification():
    ext = analyze_text("Meeting on Friday", now=NOW)
    assert ext["needs_clarification"] is True
    assert ext["due_at"].startswith("2026-12-18")  # next Friday


def test_extraction_creates_task_and_promise_proposals():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    core = RozanaCore(tmp.name)
    ext = analyze_text("I will call you tomorrow", now=NOW)
    proposals = extraction_to_proposals(core, ext, source="test")
    assert len(proposals) == 2  # task + promise
    for p in proposals:
        core.decide_proposal(p["id"], approve=True)
    assert len(core.list_tasks()) == 1
    assert len(core.list_promises()) == 1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All screenshot tests passed.")
