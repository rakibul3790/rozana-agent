"""Rozana Agent core: proposals, approval, tasks, promises and activity log.

Every automation in Rozana follows the same loop:
Trigger -> Understand -> Propose -> Approve -> Act -> Log

This module is the shared foundation. It has no web or AI dependencies so it
can be tested on its own and reused by every automation.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RISK_LEVELS = ("green", "yellow", "red")
PROPOSAL_STATUSES = ("pending", "approved", "rejected")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RozanaCore:
    """SQLite-backed core store for Rozana Agent."""

    def __init__(self, db_path: str | Path = "rozana.db") -> None:
        self.db_path = str(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS proposals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    risk TEXT NOT NULL DEFAULT 'yellow',
                    source TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    decided_at TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_at TEXT,
                    source TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS promises (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person TEXT NOT NULL DEFAULT '',
                    promise TEXT NOT NULL,
                    due_at TEXT,
                    source TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------ log
    def log(self, event: str, detail: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO activity_log (event, detail, created_at) VALUES (?, ?, ?)",
                (event, detail, _now()),
            )

    def list_log(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ proposals
    def create_proposal(
        self,
        tool: str,
        title: str,
        detail: str = "",
        payload: dict[str, Any] | None = None,
        risk: str = "yellow",
        source: str = "",
    ) -> dict[str, Any]:
        if risk not in RISK_LEVELS:
            raise ValueError(f"risk must be one of {RISK_LEVELS}")
        if not title.strip():
            raise ValueError("title is required")
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO proposals
                   (tool, title, detail, payload_json, risk, source, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (tool, title.strip(), detail, json.dumps(payload or {}), risk, source, _now()),
            )
            proposal_id = cur.lastrowid
        self.log("proposal_created", f"#{proposal_id} [{tool}] {title}")
        return self.get_proposal(proposal_id)

    def get_proposal(self, proposal_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"proposal {proposal_id} not found")
        return self._proposal_dict(row)

    def list_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM proposals"
        params: tuple[Any, ...] = ()
        if status:
            if status not in PROPOSAL_STATUSES:
                raise ValueError(f"status must be one of {PROPOSAL_STATUSES}")
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY id DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._proposal_dict(r) for r in rows]

    @staticmethod
    def _proposal_dict(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["payload"] = json.loads(data.pop("payload_json") or "{}")
        return data

    def decide_proposal(self, proposal_id: int, approve: bool) -> dict[str, Any]:
        """Approve or reject a pending proposal.

        Approving applies the proposal's payload: kind='task' creates a task,
        kind='promise' creates a promise. Red-risk proposals can never be
        auto-approved by code paths other than an explicit human decision,
        which is exactly what this method represents.
        """
        proposal = self.get_proposal(proposal_id)
        if proposal["status"] != "pending":
            raise ValueError(f"proposal {proposal_id} is already {proposal['status']}")
        new_status = "approved" if approve else "rejected"
        with self._connect() as conn:
            conn.execute(
                "UPDATE proposals SET status = ?, decided_at = ? WHERE id = ?",
                (new_status, _now(), proposal_id),
            )
        self.log(f"proposal_{new_status}", f"#{proposal_id} {proposal['title']}")
        if approve:
            self._apply_payload(proposal)
        return self.get_proposal(proposal_id)

    def _apply_payload(self, proposal: dict[str, Any]) -> None:
        payload = proposal.get("payload") or {}
        kind = payload.get("kind")
        if kind == "task":
            self.create_task(
                title=payload.get("title") or proposal["title"],
                due_at=payload.get("due_at"),
                source=proposal["source"] or proposal["tool"],
            )
        elif kind == "promise":
            self.create_promise(
                person=payload.get("person", ""),
                promise=payload.get("promise") or proposal["title"],
                due_at=payload.get("due_at"),
                source=proposal["source"] or proposal["tool"],
            )

    # ---------------------------------------------------------------- tasks
    def create_task(self, title: str, due_at: str | None = None, source: str = "") -> dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO tasks (title, due_at, source, created_at) VALUES (?, ?, ?, ?)",
                (title, due_at, source, _now()),
            )
            task_id = cur.lastrowid
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        self.log("task_created", f"#{task_id} {title}")
        return dict(row)

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------- promises
    def create_promise(
        self, person: str, promise: str, due_at: str | None = None, source: str = ""
    ) -> dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO promises (person, promise, due_at, source, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (person, promise, due_at, source, _now()),
            )
            promise_id = cur.lastrowid
            row = conn.execute("SELECT * FROM promises WHERE id = ?", (promise_id,)).fetchone()
        self.log("promise_created", f"#{promise_id} {promise}")
        return dict(row)

    def list_promises(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM promises ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------- settings
    # Only non-secret preferences live here. API keys come from environment
    # variables and are never stored in the database.
    ALLOWED_SETTINGS = {"language", "timezone", "notifications"}

    def get_settings(self) -> dict[str, str]:
        defaults = {"language": "en", "timezone": "Asia/Dhaka", "notifications": "on"}
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        defaults.update({r["key"]: r["value"] for r in rows if r["key"] in self.ALLOWED_SETTINGS})
        return defaults

    def update_settings(self, values: dict[str, str]) -> dict[str, str]:
        unknown = set(values) - self.ALLOWED_SETTINGS
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        with self._connect() as conn:
            for key, value in values.items():
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(value)),
                )
        self.log("settings_updated", ", ".join(sorted(values)))
        return self.get_settings()

    # ----------------------------------------------------------------- demo
    def seed_demo(self) -> list[dict[str, Any]]:
        """Create sample proposals so a new user can see the approval flow."""
        samples = [
            dict(
                tool="screenshot_to_task",
                title="Send the report to Karim",
                detail="Detected from a chat screenshot: 'Please send the report by tomorrow 5 PM.'",
                payload={"kind": "task", "title": "Send the report to Karim"},
                risk="yellow",
                source="demo screenshot",
            ),
            dict(
                tool="gmail_purchase_renewal",
                title="Example subscription renews soon",
                detail="Demo data: a subscription renewal was detected in Gmail. "
                       "Real Gmail scanning arrives in Step C.",
                payload={"kind": "task", "title": "Decide whether to keep the example subscription"},
                risk="yellow",
                source="demo gmail",
            ),
            dict(
                tool="promise_tracker",
                title="Promise: call mother on Friday",
                detail="Detected promise from a note: 'I will call on Friday.'",
                payload={"kind": "promise", "person": "Mother", "promise": "Call mother on Friday"},
                risk="green",
                source="demo note",
            ),
        ]
        return [self.create_proposal(**s) for s in samples]
