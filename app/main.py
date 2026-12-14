"""Rozana Agent web app (Step A: Core).

Run:
    pip install -r requirements.txt
    uvicorn app.main:app --reload

Then open http://127.0.0.1:8000
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.core import RozanaCore

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.environ.get("ROZANA_DB", "rozana.db")

app = FastAPI(title="Rozana Agent", version="0.1.0")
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
    return {"ok": True, "app": "rozana-agent", "version": "0.1.0", "step": "A-core"}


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
