"""Screenshot-to-Task analyzer.

Reads a screenshot with the user's own AI API key (Gemini or OpenAI vision)
and returns a structured extraction. The extraction is turned into proposals
in the Approval Inbox — nothing is added until the user approves.

No API key? A text fallback is included: paste the text from the screenshot
and a small Bangla/English heuristic extracts the task, date and promise.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

TOOL_NAME = "screenshot_to_task"

PROMPT = """You are Rozana, an assistant that turns screenshots into tasks.
Read the screenshot (it may be in Bangla, English, or both) and reply with
ONLY a JSON object, no markdown, in exactly this shape:

{
  "kind": "task" | "meeting" | "bill" | "shopping" | "idea" | "other",
  "title": "short task title in the screenshot's language",
  "detail": "one or two sentences: what needs doing and any important context",
  "due_at": "ISO 8601 datetime with timezone, or null if no clear date/time",
  "person": "person involved, or empty string",
  "is_promise": true/false,
  "promise_text": "the promise made, or empty string",
  "extracted_text": "the important text read from the screenshot",
  "needs_clarification": true/false,
  "clarification_question": "question to ask the user if the date or task is unclear, else empty string",
  "confidence": 0.0 to 1.0
}

Rules:
- If a date is ambiguous (for example only a weekday with no date), set
  needs_clarification to true and ask, instead of guessing silently.
- is_promise is true only when someone commits to doing something
  ("I will send it tomorrow", "আমি কাল পাঠিয়ে দেবো").
- Never invent details that are not in the screenshot.
"""


class AnalyzerError(RuntimeError):
    pass


def _today() -> datetime:
    return datetime.now(timezone.utc)


def normalize_extraction(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and clean an extraction dict from any source."""
    if not isinstance(raw, dict):
        raise AnalyzerError("AI response was not a JSON object")
    title = str(raw.get("title") or "").strip()
    if not title:
        raise AnalyzerError("Could not find a task in the screenshot")
    due_at = raw.get("due_at") or None
    if due_at:
        try:
            datetime.fromisoformat(str(due_at).replace("Z", "+00:00"))
        except ValueError:
            due_at = None
    try:
        confidence = float(raw.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    return {
        "kind": str(raw.get("kind") or "task"),
        "title": title[:200],
        "detail": str(raw.get("detail") or "").strip(),
        "due_at": due_at,
        "person": str(raw.get("person") or "").strip(),
        "is_promise": bool(raw.get("is_promise")),
        "promise_text": str(raw.get("promise_text") or "").strip(),
        "extracted_text": str(raw.get("extracted_text") or "").strip()[:4000],
        "needs_clarification": bool(raw.get("needs_clarification")),
        "clarification_question": str(raw.get("clarification_question") or "").strip(),
        "confidence": max(0.0, min(1.0, confidence)),
    }


def parse_ai_json(text: str) -> dict[str, Any]:
    """Parse JSON from an AI reply, tolerating code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S)
    try:
        return normalize_extraction(json.loads(cleaned))
    except json.JSONDecodeError as exc:
        raise AnalyzerError(f"AI returned invalid JSON: {exc}") from exc


def _post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        raise AnalyzerError(f"AI provider error {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise AnalyzerError(f"Could not reach AI provider: {exc.reason}") from exc


def analyze_with_gemini(image_bytes: bytes, mime_type: str, api_key: str, model: str) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{
            "parts": [
                {"text": PROMPT + f"\nCurrent datetime (UTC): {_today().isoformat()}"},
                {"inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }},
            ]
        }],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    data = _post_json(url, payload, {"x-goog-api-key": api_key})
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AnalyzerError("Unexpected Gemini response shape") from exc
    return parse_ai_json(text)


def analyze_with_openai(image_bytes: bytes, mime_type: str, api_key: str, model: str) -> dict:
    data_uri = f"data:{mime_type};base64," + base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT + f"\nCurrent datetime (UTC): {_today().isoformat()}"},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        }],
    }
    data = _post_json(
        "https://api.openai.com/v1/chat/completions",
        payload,
        {"Authorization": f"Bearer {api_key}"},
    )
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AnalyzerError("Unexpected OpenAI response shape") from exc
    return parse_ai_json(text)


def analyze_screenshot(image_bytes: bytes, mime_type: str) -> dict:
    """Analyze a screenshot using the configured provider and the user's key."""
    provider = os.environ.get("ROZANA_AI_PROVIDER", "gemini").lower()
    api_key = os.environ.get("ROZANA_AI_API_KEY", "").strip()
    if not api_key:
        raise AnalyzerError(
            "No AI API key configured. Set ROZANA_AI_API_KEY in your .env "
            "(see .env.example), or use the text fallback below."
        )
    if provider == "gemini":
        model = os.environ.get("ROZANA_AI_MODEL", "gemini-2.5-flash")
        return analyze_with_gemini(image_bytes, mime_type, api_key, model)
    if provider == "openai":
        model = os.environ.get("ROZANA_AI_MODEL", "gpt-4o-mini")
        return analyze_with_openai(image_bytes, mime_type, api_key, model)
    raise AnalyzerError(f"Unknown ROZANA_AI_PROVIDER: {provider} (use gemini or openai)")


# --------------------------------------------------------------- text fallback

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
    "সোমবার": 0, "মঙ্গলবার": 1, "বুধবার": 2, "বৃহস্পতিবার": 3,
    "শুক্রবার": 4, "শনিবার": 5, "রবিবার": 6,
}
_PROMISE_HINTS = (
    "i will", "i'll", "promise",
    "আমি পাঠাবো", "পাঠিয়ে দেবো", "পাঠিয়ে দেবো", "করে দেবো", "করবো",
    "দিয়ে দেবো", "দিয়ে দেবো", "কথা দিলাম",
)


def _next_weekday(today: datetime, weekday: int) -> datetime:
    days_ahead = (weekday - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def analyze_text(text: str, now: datetime | None = None) -> dict:
    """Heuristic Bangla/English extraction from pasted screenshot text."""
    cleaned = " ".join(text.split())
    if not cleaned:
        raise AnalyzerError("Text is empty")
    now = now or _today()
    lower = cleaned.lower()

    due: datetime | None = None
    needs_clarification = False
    question = ""

    date_match = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", cleaned)
    slash_match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", cleaned)
    if date_match:
        y, m, d = (int(x) for x in date_match.groups())
        due = now.replace(year=y, month=m, day=d, hour=9, minute=0, second=0, microsecond=0)
    elif slash_match:
        d, m, y = (int(x) for x in slash_match.groups())
        due = now.replace(year=y, month=m, day=d, hour=9, minute=0, second=0, microsecond=0)
    elif "tomorrow" in lower or "আগামীকাল" in cleaned:
        due = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    elif "today" in lower or "আজকে" in cleaned or "আজ" in cleaned:
        due = now.replace(hour=18, minute=0, second=0, microsecond=0)
    else:
        for name, weekday in _WEEKDAYS.items():
            if name in lower or name in cleaned:
                due = _next_weekday(now, weekday).replace(
                    hour=9, minute=0, second=0, microsecond=0)
                needs_clarification = True
                question = f"Did you mean next {name} ({due.date().isoformat()})?"
                break

    time_match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower)
    if due and time_match:
        hour = int(time_match.group(1)) % 12
        if time_match.group(3) == "pm":
            hour += 12
        due = due.replace(hour=hour, minute=int(time_match.group(2) or 0))

    is_promise = any(hint in lower or hint in cleaned for hint in _PROMISE_HINTS)
    title = re.split(r"[.!?\n।]", cleaned)[0].strip()[:120]

    return normalize_extraction({
        "kind": "task",
        "title": title,
        "detail": cleaned[:500],
        "due_at": due.isoformat() if due else None,
        "person": "",
        "is_promise": is_promise,
        "promise_text": cleaned[:300] if is_promise else "",
        "extracted_text": cleaned,
        "needs_clarification": needs_clarification,
        "clarification_question": question,
        "confidence": 0.6,
    })


def extraction_to_proposals(core, extraction: dict, source: str) -> list[dict]:
    """Create Approval Inbox proposals from an extraction.

    Always creates a task proposal; also creates a promise proposal when a
    promise was detected. Returns the created proposals.
    """
    detail = extraction["detail"]
    if extraction["needs_clarification"] and extraction["clarification_question"]:
        detail = (detail + "\n⚠️ " + extraction["clarification_question"]).strip()
    if extraction["extracted_text"]:
        detail = (detail + "\n\nFrom screenshot: " + extraction["extracted_text"][:1000]).strip()

    proposals = [core.create_proposal(
        tool=TOOL_NAME,
        title=extraction["title"],
        detail=detail,
        payload={
            "kind": "task",
            "title": extraction["title"],
            "due_at": extraction["due_at"],
        },
        risk="yellow",
        source=source,
    )]
    if extraction["is_promise"]:
        proposals.append(core.create_proposal(
            tool="promise_tracker",
            title="Promise: " + (extraction["promise_text"] or extraction["title"])[:120],
            detail="Detected in a screenshot. Approve to start tracking this promise.",
            payload={
                "kind": "promise",
                "person": extraction["person"],
                "promise": extraction["promise_text"] or extraction["title"],
                "due_at": extraction["due_at"],
            },
            risk="green",
            source=source,
        ))
    return proposals
