"""Voice note -> transcript -> task/promise proposals for approval.

Audio is transcribed with the configured AI provider (Gemini) and is not
stored. Without an AI key, paste the transcript text instead.
"""
from __future__ import annotations
import base64
import json
import os
import urllib.request

from automations.screenshot_to_task.analyzer import analyze_text, extraction_to_proposals


class VoiceError(RuntimeError):
    pass


def transcribe_audio(data: bytes, mime_type: str) -> str:
    provider = os.environ.get("ROZANA_AI_PROVIDER", "").lower()
    api_key = os.environ.get("ROZANA_AI_API_KEY", "")
    if provider != "gemini" or not api_key:
        raise VoiceError(
            "Voice transcription needs a Gemini API key "
            "(ROZANA_AI_PROVIDER=gemini). Or paste the transcript text below.")
    model = os.environ.get("ROZANA_AI_MODEL", "gemini-2.5-flash")
    payload = {"contents": [{"parts": [
        {"text": "Transcribe this voice note exactly, in its original language "
                 "(Bangla or English). Reply with the transcript only."},
        {"inline_data": {"mime_type": mime_type,
                         "data": base64.b64encode(data).decode()}},
    ]}]}
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read())
    except Exception as exc:
        raise VoiceError(f"Transcription failed: {exc}") from exc
    try:
        return result["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise VoiceError("Transcription returned no text") from exc


def route_voice_text(core, transcript: str) -> dict:
    extraction = analyze_text(transcript)
    proposals = extraction_to_proposals(core, extraction, source="voice-note")
    core.log("voice_note_routed", extraction["title"])
    return {"transcript": transcript, "extraction": extraction,
            "proposals": proposals}
