"""Important Gmail messages -> action proposals for approval.

Read-only. Only recent mail that looks like it needs action becomes a
proposal; nothing is added until the user approves.
"""
from __future__ import annotations
import re
import urllib.parse

from automations.gmail_purchase_renewal.service import _http_json

ACTION_HINTS = [
    "please", "action required", "deadline", "due", "invoice", "payment",
    "approve", "review", "reply", "meeting", "schedule", "urgent",
    "overdue", "renew", "expire", "verify", "confirm",
    "অনুরোধ", "জরুরি", "পাঠান", "দিন", "জমা",
]
SKIP_HINTS = ["newsletter", "unsubscribe", "sale", "% off", "promotion",
              "no-reply", "noreply", "notification"]


def classify_email(subject: str, snippet: str, sender: str = "") -> dict:
    text = f"{subject} {snippet} {sender}".lower()
    score = sum(1 for hint in ACTION_HINTS if hint in text)
    if any(hint in text for hint in SKIP_HINTS):
        score -= 2
    return {"needs_action": score >= 1, "score": score}


def propose_from_email(core, subject: str, snippet: str, sender: str = "") -> dict | None:
    verdict = classify_email(subject, snippet, sender)
    if not verdict["needs_action"]:
        return None
    title = subject.strip() or "Email needs action"
    proposal = core.create_proposal(
        tool="inbox-to-action", source="inbox-to-action",
        title=f"Email: {title}"[:140],
        detail=(f"From {sender}. {snippet}".strip())[:600],
        risk="yellow",
        payload={"kind": "task", "title": title[:140], "source": "inbox-to-action"},
    )
    return proposal


def scan_inbox(core, tracker, email: str, max_messages: int = 30) -> dict:
    token = tracker._access_token(email)
    headers = {"Authorization": f"Bearer {token}"}
    query = urllib.parse.urlencode({
        "q": "newer_than:14d in:inbox", "maxResults": max_messages})
    listing = _http_json(
        f"https://gmail.googleapis.com/gmail/v1/users/me/messages?{query}",
        headers=headers)
    created, scanned = [], 0
    for item in listing.get("messages", []):
        message = _http_json(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}"
            "?format=metadata&metadataHeaders=Subject&metadataHeaders=From",
            headers=headers)
        scanned += 1
        headers_map = {h["name"].lower(): h["value"] for h in
                       message.get("payload", {}).get("headers", [])}
        proposal = propose_from_email(
            core, headers_map.get("subject", ""), message.get("snippet", ""),
            headers_map.get("from", ""))
        if proposal:
            created.append(proposal)
    core.log("inbox_scanned", f"{email}: {scanned} scanned, {len(created)} proposals")
    return {"email": email, "scanned": scanned, "proposals_created": len(created),
            "proposals": created}
