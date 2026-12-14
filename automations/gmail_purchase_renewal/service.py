"""Gmail Purchase & Renewal Tracker service.

Multi-account, read-only Gmail access via Google OAuth. The user creates
their own Google Cloud OAuth client (see this folder's README) and puts the
client id/secret in .env. Refresh tokens are kept in a local file with
owner-only permissions, never in the repo and never in the database.

Each connected email gets its own section/brief, plus one combined brief.
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from automations.gmail_purchase_renewal.parser import GMAIL_SEARCH_QUERY, parse_email

SCOPES = "https://www.googleapis.com/auth/gmail.readonly openid email"
TOKEN_FILE = Path(os.environ.get("ROZANA_GMAIL_TOKENS", "data/gmail_tokens.json"))


class GmailError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _http_json(url: str, data: dict | None = None, headers: dict | None = None,
               form: bool = False) -> dict:
    body = None
    hdrs = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            hdrs["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=hdrs,
                                     method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise GmailError(f"Google API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise GmailError(f"Could not reach Google: {exc.reason}") from exc


class PurchaseTracker:
    def __init__(self, db_path: str | Path = "rozana.db",
                 token_file: str | Path | None = None) -> None:
        self.db_path = str(db_path)
        self.token_file = Path(token_file) if token_file else TOKEN_FILE
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS gmail_accounts (
                    email TEXT PRIMARY KEY,
                    connected_at TEXT NOT NULL,
                    last_sync_at TEXT
                );
                CREATE TABLE IF NOT EXISTS purchases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_email TEXT NOT NULL,
                    message_id TEXT NOT NULL DEFAULT '',
                    fingerprint TEXT NOT NULL,
                    vendor TEXT NOT NULL,
                    item TEXT NOT NULL DEFAULT '',
                    amount REAL,
                    currency TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'purchase',
                    purchased_at TEXT NOT NULL,
                    renewal_at TEXT,
                    renewal_confidence TEXT NOT NULL DEFAULT '',
                    cycle TEXT NOT NULL DEFAULT '',
                    source_subject TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(account_email, fingerprint)
                );
                """
            )

    # ---------------------------------------------------------------- tokens
    def _load_tokens(self) -> dict[str, dict]:
        if not self.token_file.exists():
            return {}
        try:
            return json.loads(self.token_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_tokens(self, tokens: dict[str, dict]) -> None:
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_file.write_text(json.dumps(tokens), encoding="utf-8")
        try:
            os.chmod(self.token_file, 0o600)
        except OSError:
            pass

    # ----------------------------------------------------------------- oauth
    @staticmethod
    def oauth_configured() -> bool:
        return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))

    @staticmethod
    def redirect_uri() -> str:
        return os.environ.get(
            "GOOGLE_REDIRECT_URI", "http://127.0.0.1:8000/api/gmail/callback")

    def auth_url(self) -> str:
        if not self.oauth_configured():
            raise GmailError(
                "Google OAuth is not configured. Create a Google Cloud OAuth "
                "client and set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in .env "
                "(steps in automations/gmail_purchase_renewal/README.md). "
                "Meanwhile you can load demo data or paste an email manually.")
        params = {
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "redirect_uri": self.redirect_uri(),
            "response_type": "code",
            "scope": SCOPES,
            "access_type": "offline",
            "prompt": "consent select_account",
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)

    def handle_callback(self, code: str) -> str:
        """Exchange the OAuth code, store the refresh token, return the email."""
        token = _http_json("https://oauth2.googleapis.com/token", form=True, data={
            "code": code,
            "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
            "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            "redirect_uri": self.redirect_uri(),
            "grant_type": "authorization_code",
        })
        access = token.get("access_token")
        if not access:
            raise GmailError("Google did not return an access token")
        info = _http_json("https://openidconnect.googleapis.com/v1/userinfo",
                          headers={"Authorization": f"Bearer {access}"})
        email = info.get("email")
        if not email:
            raise GmailError("Could not read the account email from Google")
        tokens = self._load_tokens()
        existing = tokens.get(email, {})
        tokens[email] = {
            "refresh_token": token.get("refresh_token") or existing.get("refresh_token", ""),
            "access_token": access,
        }
        if not tokens[email]["refresh_token"]:
            raise GmailError(
                "Google did not return a refresh token. Remove Rozana from your "
                "Google account permissions and connect again.")
        self._save_tokens(tokens)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO gmail_accounts (email, connected_at) VALUES (?, ?) "
                "ON CONFLICT(email) DO NOTHING", (email, _now()))
        return email

    def _access_token(self, email: str) -> str:
        tokens = self._load_tokens()
        entry = tokens.get(email)
        if not entry or not entry.get("refresh_token"):
            raise GmailError(f"{email} is not connected")
        token = _http_json("https://oauth2.googleapis.com/token", form=True, data={
            "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
            "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            "refresh_token": entry["refresh_token"],
            "grant_type": "refresh_token",
        })
        access = token.get("access_token")
        if not access:
            raise GmailError(f"Could not refresh access for {email}; reconnect the account")
        entry["access_token"] = access
        tokens[email] = entry
        self._save_tokens(tokens)
        return access

    # ------------------------------------------------------------------ sync
    def sync_account(self, email: str, max_messages: int = 100) -> dict:
        """Read purchase-related mail (read-only) and store parsed records."""
        access = self._access_token(email)
        headers = {"Authorization": f"Bearer {access}"}
        query = urllib.parse.urlencode(
            {"q": GMAIL_SEARCH_QUERY, "maxResults": max_messages})
        listing = _http_json(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages?{query}",
            headers=headers)
        found = added = 0
        for ref in listing.get("messages", []):
            message = _http_json(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{ref['id']}?format=full",
                headers=headers)
            record = self._record_from_gmail_message(message)
            if record is None:
                continue
            found += 1
            if self._store_record(email, record, message_id=ref["id"]):
                added += 1
        with self._connect() as conn:
            conn.execute("UPDATE gmail_accounts SET last_sync_at = ? WHERE email = ?",
                         (_now(), email))
        return {"email": email, "scanned": len(listing.get("messages", [])),
                "purchase_mails": found, "new_records": added}

    @staticmethod
    def _record_from_gmail_message(message: dict) -> dict | None:
        headers = {h["name"].lower(): h["value"]
                   for h in message.get("payload", {}).get("headers", [])}
        sender = headers.get("from", "")
        subject = headers.get("subject", "")
        body = PurchaseTracker._extract_body(message.get("payload", {}))
        if not body:
            body = message.get("snippet", "")
        internal_ms = int(message.get("internalDate", 0))
        email_date = (datetime.fromtimestamp(internal_ms / 1000, tz=timezone.utc)
                      if internal_ms else datetime.now(timezone.utc))
        return parse_email(sender, subject, body, email_date)

    @staticmethod
    def _extract_body(payload: dict) -> str:
        mime = payload.get("mimeType", "")
        data = payload.get("body", {}).get("data", "")
        if data and mime.startswith("text/plain"):
            try:
                return base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
            except Exception:
                return ""
        for part in payload.get("parts", []) or []:
            text = PurchaseTracker._extract_body(part)
            if text:
                return text
        return ""

    def _store_record(self, email: str, record: dict, message_id: str = "") -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT OR IGNORE INTO purchases
                   (account_email, message_id, fingerprint, vendor, item, amount,
                    currency, kind, purchased_at, renewal_at, renewal_confidence,
                    cycle, source_subject, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (email, message_id, record["fingerprint"], record["vendor"],
                 record["item"], record["amount"], record["currency"], record["kind"],
                 record["purchased_at"], record["renewal_at"],
                 record["renewal_confidence"], record["cycle"],
                 record["source_subject"], _now()))
            return cur.rowcount > 0

    # ------------------------------------------------------- manual and demo
    def import_email_text(self, email: str, sender: str, subject: str, body: str,
                          email_date: date | None = None) -> dict:
        """Parse one pasted email without Gmail access (also used in tests)."""
        record = parse_email(sender, subject, body, email_date or date.today())
        if record is None:
            raise GmailError("This email does not look like a purchase/subscription email")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO gmail_accounts (email, connected_at) VALUES (?, ?) "
                "ON CONFLICT(email) DO NOTHING", (email, _now()))
        added = self._store_record(email, record, message_id="manual")
        return {"added": added, "record": record}

    def seed_demo(self) -> dict:
        """Clearly-labelled demo data across two accounts, for trying the UI."""
        today = date.today()
        samples = [
            ("demo-personal@example.com", "Netflix <info@netflix.com>",
             "Your Netflix receipt",
             f"Thanks for your payment of $15.49. Your subscription renews on "
             f"{(today + timedelta(days=6)).strftime('%B %d, %Y')}. Monthly plan.",
             today - timedelta(days=24)),
            ("demo-personal@example.com", "Spotify <no-reply@spotify.com>",
             "Your Spotify Premium receipt",
             "Payment successful: $11.99 per month. Premium subscription.",
             today - timedelta(days=10)),
            ("demo-work@example.com", "Amazon <auto-confirm@amazon.com>",
             "Your Amazon order confirmation",
             "Order total: $49.99. Thanks for your purchase.",
             today - timedelta(days=3)),
            ("demo-work@example.com", "Notion <notify@notion.so>",
             "Your Notion trial ends soon",
             f"Your free trial ends on {(today + timedelta(days=2)).strftime('%B %d, %Y')}, "
             f"then $10.00 per month.",
             today - timedelta(days=12)),
        ]
        added = 0
        for email, sender, subject, body, when in samples:
            if self.import_email_text(email, sender, subject, body, when)["added"]:
                added += 1
        return {"demo": True, "added": added}

    # -------------------------------------------------------------- accounts
    def list_accounts(self) -> list[dict]:
        tokens = self._load_tokens()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM gmail_accounts ORDER BY email").fetchall()
        return [{**dict(r), "connected": r["email"] in tokens} for r in rows]

    def disconnect(self, email: str) -> dict:
        """Remove the token and all stored data for one account."""
        tokens = self._load_tokens()
        tokens.pop(email, None)
        self._save_tokens(tokens)
        with self._connect() as conn:
            conn.execute("DELETE FROM purchases WHERE account_email = ?", (email,))
            conn.execute("DELETE FROM gmail_accounts WHERE email = ?", (email,))
        return {"disconnected": email}

    # --------------------------------------------------------------- briefs
    def _purchases(self, email: str | None = None) -> list[dict]:
        query = "SELECT * FROM purchases"
        params: tuple = ()
        if email:
            query += " WHERE account_email = ?"
            params = (email,)
        query += " ORDER BY purchased_at DESC, id DESC"
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    @staticmethod
    def _brief(records: list[dict], today: date) -> dict:
        totals: dict[str, float] = {}
        monthly: dict[str, float] = {}
        for r in records:
            if r["amount"] is None:
                continue
            sign = -1 if r["kind"] == "refund" else 1
            totals[r["currency"]] = totals.get(r["currency"], 0) + sign * r["amount"]
            if r["kind"] in ("subscription", "trial"):
                per_month = r["amount"] / 12 if r["cycle"] == "yearly" else r["amount"]
                monthly[r["currency"]] = monthly.get(r["currency"], 0) + per_month
        upcoming = []
        for r in records:
            if not r["renewal_at"]:
                continue
            renewal = date.fromisoformat(r["renewal_at"])
            days = (renewal - today).days
            if -3 <= days <= 30:
                upcoming.append({**r, "days_until_renewal": days})
        upcoming.sort(key=lambda r: r["renewal_at"])
        return {
            "record_count": len(records),
            "totals_by_currency": {k: round(v, 2) for k, v in totals.items()},
            "monthly_subscription_by_currency": {k: round(v, 2) for k, v in monthly.items()},
            "upcoming_renewals": upcoming,
            "alerts": [r for r in upcoming if r["days_until_renewal"] <= 7],
            "purchases": records,
        }

    def overview(self, today: date | None = None) -> dict:
        """Combined brief plus a separate brief section per email account."""
        today = today or date.today()
        accounts = []
        for account in self.list_accounts():
            email = account["email"]
            accounts.append({
                **account,
                "brief": self._brief(self._purchases(email), today),
            })
        return {
            "oauth_configured": self.oauth_configured(),
            "combined": self._brief(self._purchases(), today),
            "accounts": accounts,
        }
