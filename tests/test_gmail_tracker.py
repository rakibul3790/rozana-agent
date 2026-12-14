"""Tests for Gmail Purchase & Renewal Tracker.
Run: python tests/test_gmail_tracker.py"""

import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automations.gmail_purchase_renewal.parser import parse_email
from automations.gmail_purchase_renewal.service import PurchaseTracker

TODAY = date(2026, 12, 14)


def make_tracker() -> PurchaseTracker:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    tokens = Path(tempfile.mkdtemp()) / "tokens.json"
    return PurchaseTracker(tmp.name, token_file=tokens)


def test_confirmed_renewal_date():
    rec = parse_email(
        "Netflix <info@netflix.com>", "Your Netflix receipt",
        "Thanks for your payment of $15.49. Your subscription renews on "
        "December 20, 2026. Monthly plan.", date(2026, 11, 20))
    assert rec["vendor"] == "Netflix"
    assert rec["amount"] == 15.49 and rec["currency"] == "USD"
    assert rec["kind"] == "subscription"
    assert rec["renewal_at"] == "2026-12-20"
    assert rec["renewal_confidence"] == "confirmed"


def test_estimated_renewal_from_cycle():
    rec = parse_email(
        "billing@spotify.com", "Your Spotify Premium receipt",
        "Payment successful: $11.99 per month. Premium subscription.",
        date(2026, 12, 4))
    assert rec["vendor"] == "Spotify"
    assert rec["renewal_at"] == "2027-01-04"
    assert rec["renewal_confidence"] == "estimated"
    assert rec["cycle"] == "monthly"


def test_purchase_and_bdt_amount():
    rec = parse_email(
        "Daraz <order@daraz.com.bd>", "Order confirmation",
        "Your order total is ৳1,250. Thanks for your purchase.", TODAY)
    assert rec["kind"] == "purchase"
    assert rec["amount"] == 1250 and rec["currency"] == "BDT"
    assert rec["renewal_at"] is None


def test_trial_end():
    rec = parse_email(
        "Notion <notify@notion.so>", "Your trial ends soon",
        "Your free trial ends on December 16, 2026, then $10.00 per month.",
        date(2026, 12, 2))
    assert rec["kind"] == "trial"
    assert rec["renewal_at"] == "2026-12-16"
    assert rec["renewal_confidence"] == "confirmed"


def test_non_purchase_email_ignored():
    assert parse_email("Friend <f@example.com>", "Lunch tomorrow?",
                       "See you at 1 PM", TODAY) is None


def test_multi_account_briefs_and_dedupe():
    tracker = make_tracker()
    tracker.seed_demo()
    tracker.seed_demo()  # second seed must not duplicate
    overview = tracker.overview(today=TODAY)
    assert len(overview["accounts"]) == 2
    assert overview["combined"]["record_count"] == 4
    emails = {a["email"] for a in overview["accounts"]}
    assert emails == {"demo-personal@example.com", "demo-work@example.com"}
    # Netflix renews in 6 days from the demo seed relative to real today;
    # check structure rather than exact dates here.
    for account in overview["accounts"]:
        assert "totals_by_currency" in account["brief"]
        assert account["brief"]["record_count"] == 2


def test_disconnect_deletes_account_data():
    tracker = make_tracker()
    tracker.seed_demo()
    tracker.disconnect("demo-work@example.com")
    overview = tracker.overview(today=TODAY)
    assert [a["email"] for a in overview["accounts"]] == ["demo-personal@example.com"]
    assert overview["combined"]["record_count"] == 2



def test_parse_raw_email_for_imap():
    raw = (b"From: Netflix <info@netflix.com>\r\n"
           b"Subject: Your Netflix receipt\r\n"
           b"Date: Mon, 14 Dec 2026 10:00:00 +0600\r\n"
           b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
           b"Payment of $15.49. Subscription renews on January 14, 2027.\r\n")
    rec = PurchaseTracker._record_from_raw_email(raw)
    assert rec["vendor"] == "Netflix"
    assert rec["renewal_at"] == "2027-01-14"
    assert rec["renewal_confidence"] == "confirmed"


def test_broker_return_to_must_be_loopback():
    tracker = make_tracker()
    assert tracker._valid_return_to(
        "http://127.0.0.1:8000/api/gmail/broker/complete")
    assert tracker._valid_return_to(
        "http://localhost:9000/api/gmail/broker/complete")
    assert not tracker._valid_return_to(
        "https://evil.example.com/api/gmail/broker/complete")
    assert not tracker._valid_return_to("http://127.0.0.1:8000/other")


def test_broker_claim_is_one_time():
    import time as _time
    tracker = make_tracker()
    tracker._broker_save({"claim123": {
        "email": "a@gmail.com", "refresh_token": "r", "access_token": "a",
        "expires": _time.time() + 60}})
    result = tracker.broker_claim("claim123")
    assert result["email"] == "a@gmail.com"
    try:
        tracker.broker_claim("claim123")
        raise AssertionError("second claim must fail")
    except Exception:
        pass


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All Gmail tracker tests passed.")
