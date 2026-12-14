"""Parse purchase / subscription information out of an email.

Deterministic and testable: given sender, subject, body and date, extract
vendor, amount, currency, kind (purchase/subscription/trial/refund), billing
cycle and the next renewal date.

Honesty rule: a renewal date written in the email is "confirmed"; a date
calculated from the billing cycle is "estimated" and always labelled so.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta
from typing import Any

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
}

# Gmail search query: only purchase-related mail is ever read.
GMAIL_SEARCH_QUERY = (
    "(receipt OR invoice OR \"order confirmation\" OR \"payment successful\" "
    "OR subscription OR renewal OR \"renews on\" OR \"billing\" OR \"trial ends\" "
    "OR \"your payment\" OR purchased) newer_than:2y"
)

_AMOUNT_PATTERNS = [
    (re.compile(r"\$\s?([\d,]+\.\d{2})"), "USD"),
    (re.compile(r"\bUSD\s?([\d,]+(?:\.\d{2})?)", re.I), "USD"),
    (re.compile(r"৳\s?([\d,]+(?:\.\d{2})?)"), "BDT"),
    (re.compile(r"\b(?:BDT|Tk\.?|Taka)\s?([\d,]+(?:\.\d{2})?)", re.I), "BDT"),
    (re.compile(r"€\s?([\d,]+\.\d{2})"), "EUR"),
    (re.compile(r"£\s?([\d,]+\.\d{2})"), "GBP"),
]

_RENEWAL_HINTS = (
    "renews on", "renewal date", "next billing", "next payment",
    "will be charged on", "charged on", "billing date", "trial ends",
    "trial will end", "subscription renews", "auto-renew",
)
_SUBSCRIPTION_HINTS = (
    "subscription", "renews", "renewal", "billing cycle", "per month",
    "/month", "monthly plan", "yearly plan", "annual plan", "membership",
)
_TRIAL_HINTS = ("trial", "free trial")
_REFUND_HINTS = ("refund", "refunded", "money back")
_PURCHASE_HINTS = (
    "receipt", "invoice", "order", "payment successful", "purchased",
    "your payment", "amount paid", "total",
)


def _parse_amount(text: str) -> tuple[float | None, str]:
    """Largest plausible amount wins (totals beat per-item prices)."""
    best: tuple[float, str] | None = None
    for pattern, currency in _AMOUNT_PATTERNS:
        for match in pattern.finditer(text):
            try:
                value = float(match.group(1).replace(",", ""))
            except ValueError:
                continue
            if best is None or value > best[0]:
                best = (value, currency)
    if best is None:
        return None, ""
    return best


def _parse_date_text(text: str) -> date | None:
    text = text.strip().strip(".,)")
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", text)
    if m and m.group(1).lower() in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})", text)
    if m and m.group(2).lower() in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def _find_renewal_date(text: str) -> date | None:
    lower = text.lower()
    for hint in _RENEWAL_HINTS:
        idx = lower.find(hint)
        while idx != -1:
            window = text[idx: idx + 80]
            found = _parse_date_text(window)
            if found:
                return found
            idx = lower.find(hint, idx + len(hint))
    return None


def _billing_cycle(text: str) -> str:
    lower = text.lower()
    if any(h in lower for h in ("per year", "/year", "yearly", "annual", "per annum")):
        return "yearly"
    if any(h in lower for h in ("per month", "/month", "monthly", "each month")):
        return "monthly"
    if any(h in lower for h in ("per week", "/week", "weekly")):
        return "weekly"
    return ""


def _add_cycle(start: date, cycle: str) -> date:
    if cycle == "weekly":
        return start + timedelta(days=7)
    if cycle == "yearly":
        try:
            return start.replace(year=start.year + 1)
        except ValueError:  # Feb 29
            return start.replace(year=start.year + 1, day=28)
    # monthly (default estimate for subscriptions)
    month = start.month + 1
    year = start.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    day = min(start.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
                          else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def vendor_from_sender(sender: str) -> str:
    """'Netflix <info@netflix.com>' -> 'Netflix'; 'billing@spotify.com' -> 'Spotify'."""
    name_match = re.match(r'\s*"?([^"<]+?)"?\s*<', sender)
    if name_match and name_match.group(1).strip():
        name = name_match.group(1).strip()
        if "@" not in name:
            return name
    domain_match = re.search(r"@([\w-]+)\.", sender)
    if domain_match:
        return domain_match.group(1).replace("-", " ").title()
    return sender.strip()[:60] or "Unknown"


def parse_email(
    sender: str,
    subject: str,
    body: str,
    email_date: datetime | date,
) -> dict[str, Any] | None:
    """Extract a purchase record, or None if the email is not purchase-related."""
    text = f"{subject}\n{body}"
    lower = text.lower()
    is_trial = any(h in lower for h in _TRIAL_HINTS)
    is_subscription = any(h in lower for h in _SUBSCRIPTION_HINTS)
    is_refund = any(h in lower for h in _REFUND_HINTS)
    is_purchase = any(h in lower for h in _PURCHASE_HINTS)
    amount, currency = _parse_amount(text)

    if not (is_trial or is_subscription or is_refund or is_purchase):
        return None
    if amount is None and not (is_trial or is_subscription):
        return None

    if isinstance(email_date, datetime):
        purchased = email_date.date()
    else:
        purchased = email_date

    if is_refund:
        kind = "refund"
    elif is_trial:
        kind = "trial"
    elif is_subscription:
        kind = "subscription"
    else:
        kind = "purchase"

    cycle = _billing_cycle(text)
    renewal = _find_renewal_date(text)
    renewal_confidence = ""
    if renewal:
        renewal_confidence = "confirmed"
    elif kind in ("subscription", "trial"):
        renewal = _add_cycle(purchased, cycle or "monthly")
        renewal_confidence = "estimated"
        if not cycle:
            cycle = "monthly"

    vendor = vendor_from_sender(sender)
    fingerprint = hashlib.sha1(
        f"{vendor.lower()}|{amount}|{currency}|{purchased.isoformat()}|{kind}".encode()
    ).hexdigest()[:16]

    return {
        "vendor": vendor,
        "item": subject.strip()[:200],
        "amount": amount,
        "currency": currency,
        "kind": kind,
        "purchased_at": purchased.isoformat(),
        "renewal_at": renewal.isoformat() if renewal else None,
        "renewal_confidence": renewal_confidence,
        "cycle": cycle,
        "source_subject": subject.strip()[:200],
        "fingerprint": fingerprint,
    }
