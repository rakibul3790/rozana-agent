"""Rozana Agent web app (Step A: Core).

Run:
    pip install -r requirements.txt
    uvicorn app.main:app --reload

Then open http://127.0.0.1:8000
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.core import RozanaCore
from automations.gmail_purchase_renewal.service import GmailError, PurchaseTracker
from automations.promise_tracker.service import (
    PromiseError, PromiseTracker, followup_draft)
from automations.daily_brief.service import build_daily_brief
from automations.inbox_to_action.service import propose_from_email, scan_inbox
from automations.voice_note_router.service import (
    VoiceError, route_voice_text, transcribe_audio)
from automations.screenshot_to_task.analyzer import (
    AnalyzerError,
    analyze_screenshot,
    analyze_text,
    extraction_to_proposals,
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.environ.get("ROZANA_DB", "rozana.db")

app = FastAPI(title="Rozana Agent", version="0.1.0")
core = RozanaCore(DB_PATH)
tracker = PurchaseTracker(DB_PATH)
promises = PromiseTracker(DB_PATH)


class ProposalIn(BaseModel):
    tool: str
    title: str
    detail: str = ""
    payload: dict = {}
    risk: str = "yellow"
    source: str = ""


class SettingsIn(BaseModel):
    language: str | None = None
    timezone: str | None = None
    notifications: str | None = None


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "app": "rozana-agent", "version": "0.1.0", "step": "E-v0.1.0-release"}


@app.get("/api/proposals")
def list_proposals(status: str | None = None) -> list[dict]:
    try:
        return core.list_proposals(status)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/proposals", status_code=201)
def create_proposal(body: ProposalIn) -> dict:
    try:
        return core.create_proposal(
            tool=body.tool,
            title=body.title,
            detail=body.detail,
            payload=body.payload,
            risk=body.risk,
            source=body.source,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: int) -> dict:
    return _decide(proposal_id, True)


@app.post("/api/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int) -> dict:
    return _decide(proposal_id, False)


def _decide(proposal_id: int, approve: bool) -> dict:
    try:
        return core.decide_proposal(proposal_id, approve)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/demo/seed", status_code=201)
def seed_demo() -> list[dict]:
    return core.seed_demo()


@app.get("/api/tasks")
def list_tasks() -> list[dict]:
    return core.list_tasks()


@app.get("/api/promises")
def list_promises() -> list[dict]:
    return promises.list_promises()


@app.get("/api/log")
def list_log() -> list[dict]:
    return core.list_log()


@app.get("/api/settings")
def get_settings() -> dict:
    return core.get_settings()


@app.put("/api/settings")
def update_settings(body: SettingsIn) -> dict:
    values = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        return core.update_settings(values)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


# ---------------------------------------------------------- Screenshot-to-Task

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class ScreenshotTextIn(BaseModel):
    text: str


@app.post("/api/screenshot", status_code=201)
async def screenshot_to_task(file: UploadFile = File(...)) -> dict:
    """Upload a screenshot; AI reads it and proposes task(s) for approval.

    The image itself is not stored — only the extracted text is kept, inside
    the proposal, so the user can verify what the AI read.
    """
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, f"Unsupported file type: {file.content_type}. "
                                 "Upload a PNG, JPG, WEBP or GIF screenshot.")
    image_bytes = await file.read()
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Screenshot is larger than 10 MB.")
    if not image_bytes:
        raise HTTPException(400, "Uploaded file is empty.")
    try:
        extraction = analyze_screenshot(image_bytes, file.content_type)
    except AnalyzerError as exc:
        raise HTTPException(502, str(exc)) from exc
    proposals = extraction_to_proposals(core, extraction, source=f"screenshot:{file.filename}")
    core.log("screenshot_analyzed", extraction["title"])
    return {"extraction": extraction, "proposals": proposals}


@app.post("/api/screenshot/text", status_code=201)
def screenshot_text_to_task(body: ScreenshotTextIn) -> dict:
    """Text fallback: paste the text from a screenshot (no API key needed)."""
    try:
        extraction = analyze_text(body.text)
    except AnalyzerError as exc:
        raise HTTPException(400, str(exc)) from exc
    proposals = extraction_to_proposals(core, extraction, source="screenshot-text")
    core.log("screenshot_text_analyzed", extraction["title"])
    return {"extraction": extraction, "proposals": proposals}


# ------------------------------------------------- Gmail Purchase & Renewal

class GmailImportIn(BaseModel):
    email: str
    sender: str
    subject: str
    body: str


@app.get("/api/gmail/overview")
def gmail_overview() -> dict:
    return tracker.overview()


@app.get("/api/gmail/connect")
def gmail_connect(request: Request) -> dict:
    """Own OAuth client if configured, otherwise Rozana Connect broker."""
    if tracker.oauth_configured():
        return {"auth_url": tracker.auth_url(), "via": "own-client"}
    local_base = str(request.base_url).rstrip("/")
    return {"auth_url": tracker.connect_via_broker_url(local_base),
            "via": "rozana-connect"}


@app.get("/api/gmail/callback")
def gmail_callback(code: str = "", error: str = "", state: str = "") -> RedirectResponse:
    if error or not code:
        return RedirectResponse("/?gmail=error")
    try:
        if state:  # broker flow: hand tokens back to the local instance
            return RedirectResponse(tracker.broker_callback(code, state))
        email = tracker.handle_callback(code)
    except GmailError:
        return RedirectResponse("/?gmail=error")
    core.log("gmail_connected", email)
    return RedirectResponse("/?gmail=connected")


@app.get("/api/gmail/broker/start")
def gmail_broker_start(return_to: str = "") -> RedirectResponse:
    """Rozana Connect broker entry point for self-hosted instances."""
    try:
        return RedirectResponse(tracker.broker_start(return_to))
    except GmailError as exc:
        raise HTTPException(400, str(exc)) from exc


class BrokerClaimIn(BaseModel):
    claim: str


@app.post("/api/gmail/broker/claim")
def gmail_broker_claim(body: BrokerClaimIn) -> dict:
    try:
        return tracker.broker_claim(body.claim)
    except GmailError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/gmail/broker/complete")
def gmail_broker_complete(claim: str = "") -> RedirectResponse:
    """Local side: receive the one-time claim and store tokens locally."""
    try:
        email = tracker.complete_broker_claim(claim)
    except Exception:
        return RedirectResponse("/?gmail=error")
    core.log("gmail_connected_broker", email)
    return RedirectResponse("/?gmail=connected")


@app.post("/api/gmail/sync")
def gmail_sync(email: str | None = None) -> dict:
    accounts = [a["email"] for a in tracker.list_accounts() if a["connected"]]
    if email:
        accounts = [email]
    if not accounts:
        raise HTTPException(400, "No connected Gmail account. Connect one first, "
                                 "or load demo data to try the tracker.")
    results = []
    for account in accounts:
        try:
            results.append(tracker.sync_account(account))
        except GmailError as exc:
            results.append({"email": account, "error": str(exc)})
    core.log("gmail_sync", ", ".join(accounts))
    return {"results": results, "overview": tracker.overview()}


@app.delete("/api/gmail/accounts/{email}")
def gmail_disconnect(email: str) -> dict:
    result = tracker.disconnect(email)
    core.log("gmail_disconnected", email)
    return result


@app.post("/api/gmail/import", status_code=201)
def gmail_import(body: GmailImportIn) -> dict:
    """Paste one purchase email manually (works without Gmail access)."""
    try:
        return tracker.import_email_text(body.email, body.sender, body.subject, body.body)
    except GmailError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/gmail/demo", status_code=201)
def gmail_demo() -> dict:
    result = tracker.seed_demo()
    core.log("gmail_demo_seeded", str(result["added"]))
    return {**result, "overview": tracker.overview()}


# ------------------------------------------------------------ Promise Tracker

class PromiseIn(BaseModel):
    person: str = ""
    promise: str
    due_at: str | None = None


class PromiseDetectIn(BaseModel):
    text: str
    person: str = ""


@app.post("/api/promises", status_code=201)
def add_promise(body: PromiseIn) -> dict:
    try:
        record = promises.add_promise(body.person, body.promise, body.due_at)
    except PromiseError as exc:
        raise HTTPException(400, str(exc)) from exc
    core.log("promise_added_manual", record["promise"])
    return record


@app.post("/api/promises/detect", status_code=201)
def detect_promise(body: PromiseDetectIn) -> dict:
    try:
        return promises.propose_from_text(core, body.text, person=body.person)
    except PromiseError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/promises/stats")
def promise_stats() -> dict:
    return {"stats": promises.stats(), "reminders": promises.reminders()}


@app.post("/api/promises/{promise_id}/complete")
def complete_promise(promise_id: int) -> dict:
    try:
        record = promises.complete(promise_id)
    except PromiseError as exc:
        raise HTTPException(409, str(exc)) from exc
    core.log("promise_done", record["promise"])
    return record


@app.post("/api/promises/{promise_id}/cancel")
def cancel_promise(promise_id: int) -> dict:
    try:
        record = promises.cancel(promise_id)
    except PromiseError as exc:
        raise HTTPException(409, str(exc)) from exc
    core.log("promise_cancelled", record["promise"])
    return record


@app.post("/api/promises/{promise_id}/followup-draft")
def promise_followup_draft(promise_id: int, language: str = "en") -> dict:
    try:
        record = promises.get_promise(promise_id)
    except PromiseError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"draft": followup_draft(record, language=language),
            "note": "Draft only — Rozana never sends messages for you."}


@app.post("/api/promises/scan-gmail")
def scan_gmail_promises(email: str) -> dict:
    """Explicit scan of sent mail for promises (read-only, proposals only)."""
    try:
        result = promises.scan_gmail_sent(core, tracker, email)
    except Exception as exc:  # GmailError and friends
        raise HTTPException(400, str(exc)) from exc
    core.log("promise_gmail_scan", email)
    return result


class GmailImapIn(BaseModel):
    email: str
    app_password: str


@app.post("/api/gmail/connect-imap", status_code=201)
def gmail_connect_imap(body: GmailImapIn) -> dict:
    """Connect Gmail with an App Password (quick setup, read-only IMAP)."""
    try:
        result = tracker.connect_imap(body.email, body.app_password)
    except GmailError as exc:
        raise HTTPException(400, str(exc)) from exc
    core.log("gmail_connected_imap", body.email)
    return {**result, "overview": tracker.overview()}


class OAuthClientIn(BaseModel):
    client_id: str
    client_secret: str


@app.post("/api/gmail/oauth-config", status_code=201)
def gmail_oauth_config(body: OAuthClientIn) -> dict:
    """Save the owner's Google OAuth client (server-side, owner-only file)."""
    try:
        result = tracker.save_oauth_client(body.client_id, body.client_secret)
    except GmailError as exc:
        raise HTTPException(400, str(exc)) from exc
    core.log("gmail_oauth_configured", "client saved")
    return result


# ------------------------------------------------- Daily Brief / Voice / Inbox
@app.get("/api/daily-brief")
def daily_brief() -> dict:
    return build_daily_brief(core, promises, tracker)


class VoiceTextIn(BaseModel):
    text: str


@app.post("/api/voice/text", status_code=201)
def voice_text(body: VoiceTextIn) -> dict:
    if not body.text.strip():
        raise HTTPException(400, "Transcript text is empty")
    return route_voice_text(core, body.text.strip())


@app.post("/api/voice", status_code=201)
async def voice_note(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(413, "Audio file too large (max 20 MB)")
    mime = file.content_type or "audio/mpeg"
    try:
        transcript = transcribe_audio(data, mime)
    except VoiceError as exc:
        raise HTTPException(400, str(exc)) from exc
    return route_voice_text(core, transcript)


class InboxEmailIn(BaseModel):
    subject: str = ""
    snippet: str = ""
    sender: str = ""


@app.post("/api/inbox/email", status_code=201)
def inbox_email(body: InboxEmailIn) -> dict:
    proposal = propose_from_email(core, body.subject, body.snippet, body.sender)
    return {"needs_action": proposal is not None, "proposal": proposal}


@app.post("/api/inbox/scan")
def inbox_scan(email: str) -> dict:
    try:
        return scan_inbox(core, tracker, email)
    except Exception as exc:
        raise HTTPException(400, str(exc)[:300]) from exc
