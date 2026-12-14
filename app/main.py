"""Rozana Agent web app (Step A: Core).

Run:
    pip install -r requirements.txt
    uvicorn app.main:app --reload

Then open http://127.0.0.1:8000
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.core import RozanaCore
from automations.screenshot_to_task.analyzer import (
    AnalyzerError,
    analyze_screenshot,
    analyze_text,
    extraction_to_proposals,
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.environ.get("ROZANA_DB", "rozana.db")

app = FastAPI(title="Rozana Agent", version="0.2.0")
core = RozanaCore(DB_PATH)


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
    return {"ok": True, "app": "rozana-agent", "version": "0.2.0", "step": "B-screenshot-to-task"}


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
    return core.list_promises()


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
