"""Promise Tracker service.

Promises arrive from screenshots, email, pasted text, or manual entry.
Each one is proposed first (Approval Inbox) unless the user adds it manually.
Rozana then tracks it: due-soon and overdue warnings, completion, and an
honest kept-rate. Follow-up messages are drafted, never sent automatically.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from automations.screenshot_to_task.analyzer import analyze_text

TOOL_NAME = "promise_tracker"


class PromiseError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def detect_promise(text: str, person: str = "",
                   now: datetime | None = None) -> dict[str, Any] | None:
    """Detect a promise in Bangla/English text. None if there is no promise."""
    extraction = analyze_text(text, now=now)
    if not extraction["is_promise"]:
        return None
    return {
        "person": person or extraction["person"],
        "promise": extraction["promise_text"] or extraction["title"],
        "due_at": extraction["due_at"],
        "needs_clarification": extraction["needs_clarification"],
        "clarification_question": extraction["clarification_question"],
    }


def followup_draft(promise: dict[str, Any], language: str = "en") -> str:
    """A polite heads-up draft. Rozana drafts; the human sends."""
    person = promise.get("person") or ("আপনি" if language == "bn" else "there")
    text = promise.get("promise", "")
    due = (promise.get("due_at") or "")[:10]
    if language == "bn":
        return (f"আসসালামু আলাইকুম {person}, আমি কথা দিয়েছিলাম: {text}"
                + (f" (তারিখ: {due})" if due else "")
                + "। একটু দেরি হতে পারে, আগেই জানিয়ে রাখলাম। দুঃখিত, "
                  "যত দ্রুত সম্ভব শেষ করে জানাচ্ছি।")
    return (f"Hi {person}, a quick heads-up on my promise: {text}"
            + (f" (due {due})" if due else "")
            + ". It may take a little longer than planned — sorry about that, "
              "I will update you as soon as it is done.")


class PromiseTracker:
    def __init__(self, db_path: str | Path = "rozana.db") -> None:
        self.db_path = str(db_path)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _migrate(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS promises (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person TEXT NOT NULL DEFAULT '',
                    promise TEXT NOT NULL,
                    due_at TEXT,
                    source TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                )""")
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(promises)")}
            if "completed_at" not in columns:
                conn.execute("ALTER TABLE promises ADD COLUMN completed_at TEXT")

    # ------------------------------------------------------------------ CRUD
    def add_promise(self, person: str, promise: str, due_at: str | None = None,
                    source: str = "manual") -> dict[str, Any]:
        if not promise.strip():
            raise PromiseError("Promise text is required")
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO promises (person, promise, due_at, source, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (person.strip(), promise.strip(), due_at, source, _now()))
            promise_id = cur.lastrowid
        return self.get_promise(promise_id)

    def get_promise(self, promise_id: int, today: date | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM promises WHERE id = ?",
                               (promise_id,)).fetchone()
        if row is None:
            raise PromiseError(f"Promise {promise_id} not found")
        return self._enrich(dict(row), today or date.today())

    @staticmethod
    def _enrich(record: dict[str, Any], today: date) -> dict[str, Any]:
        status = record.get("status") or "open"
        computed = status
        days_left = None
        if status == "open" and record.get("due_at"):
            try:
                due = date.fromisoformat(str(record["due_at"])[:10])
                days_left = (due - today).days
                if days_left < 0:
                    computed = "overdue"
                elif days_left <= 2:
                    computed = "due_soon"
            except ValueError:
                pass
        record["computed_status"] = computed
        record["days_left"] = days_left
        return record

    def list_promises(self, today: date | None = None) -> list[dict[str, Any]]:
        today = today or date.today()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM promises ORDER BY "
                "CASE WHEN status='open' THEN 0 ELSE 1 END, "
                "due_at IS NULL, due_at ASC, id DESC").fetchall()
        return [self._enrich(dict(r), today) for r in rows]

    def _set_status(self, promise_id: int, status: str) -> dict[str, Any]:
        current = self.get_promise(promise_id)
        if current["status"] != "open":
            raise PromiseError(f"Promise {promise_id} is already {current['status']}")
        with self._connect() as conn:
            conn.execute(
                "UPDATE promises SET status = ?, completed_at = ? WHERE id = ?",
                (status, _now() if status == "done" else None, promise_id))
        return self.get_promise(promise_id)

    def complete(self, promise_id: int) -> dict[str, Any]:
        return self._set_status(promise_id, "done")

    def cancel(self, promise_id: int) -> dict[str, Any]:
        return self._set_status(promise_id, "cancelled")

    # ------------------------------------------------------- reminders/stats
    def reminders(self, today: date | None = None) -> list[dict[str, Any]]:
        """Open promises that need attention: overdue first, then due soon."""
        items = [p for p in self.list_promises(today)
                 if p["computed_status"] in ("overdue", "due_soon")]
        items.sort(key=lambda p: (p["days_left"] if p["days_left"] is not None else 999))
        return items

    def stats(self, today: date | None = None) -> dict[str, Any]:
        items = self.list_promises(today)
        done = sum(1 for p in items if p["status"] == "done")
        cancelled = sum(1 for p in items if p["status"] == "cancelled")
        overdue = sum(1 for p in items if p["computed_status"] == "overdue")
        due_soon = sum(1 for p in items if p["computed_status"] == "due_soon")
        open_count = sum(1 for p in items if p["status"] == "open")
        decided = done + cancelled + overdue
        return {
            "total": len(items),
            "open": open_count,
            "done": done,
            "cancelled": cancelled,
            "overdue": overdue,
            "due_soon": due_soon,
            "kept_rate": round(done / decided, 2) if decided else None,
        }

    # -------------------------------------------------------------- detection
    def propose_from_text(self, core, text: str, person: str = "",
                          source: str = "promise-detect") -> dict[str, Any]:
        """Detect a promise in text and put it in the Approval Inbox."""
        detected = detect_promise(text, person=person)
        if detected is None:
            raise PromiseError(
                "No promise detected in that text. Try wording like "
                "\"I will send it tomorrow\" or \"আমি আগামীকাল পাঠিয়ে দেবো\".")
        detail = "Detected promise. Approve to start tracking it."
        if detected["needs_clarification"]:
            detail += "\n⚠️ " + detected["clarification_question"]
        proposal = core.create_proposal(
            tool=TOOL_NAME,
            title="Promise: " + detected["promise"][:120],
            detail=detail,
            payload={"kind": "promise", "person": detected["person"],
                     "promise": detected["promise"], "due_at": detected["due_at"]},
            risk="green",
            source=source,
        )
        return {"detected": detected, "proposal": proposal}

    def scan_gmail_sent(self, core, purchase_tracker, email: str,
                        max_messages: int = 50) -> dict[str, Any]:
        """Explicit, user-triggered scan of sent mail for promises.

        Read-only. Only runs when the user presses the button; every find
        becomes an Approval Inbox proposal, never auto-added.
        """
        from automations.gmail_purchase_renewal.service import (
            GmailError, _http_json)
        import urllib.parse

        access = purchase_tracker._access_token(email)
        headers = {"Authorization": f"Bearer {access}"}
        query = urllib.parse.urlencode({
            "q": 'in:sent ("I will" OR "I\'ll" OR promise) newer_than:90d',
            "maxResults": max_messages,
        })
        listing = _http_json(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages?{query}",
            headers=headers)
        proposals = []
        for ref in listing.get("messages", []):
            message = _http_json(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{ref['id']}?format=full",
                headers=headers)
            headers_map = {h["name"].lower(): h["value"]
                           for h in message.get("payload", {}).get("headers", [])}
            body = purchase_tracker._extract_body(message.get("payload", {})) \
                or message.get("snippet", "")
            person = re.sub(r"\s*<[^>]+>", "", headers_map.get("to", "")).strip()
            try:
                result = self.propose_from_text(
                    core, body, person=person, source=f"gmail-sent:{email}")
                proposals.append(result["proposal"])
            except PromiseError:
                continue
        return {"email": email, "scanned": len(listing.get("messages", [])),
                "proposals_created": len(proposals)}
