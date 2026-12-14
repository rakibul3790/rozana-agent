# Changelog

## v0.1.0 — First release (2026-12-14)

The first three hero tools, built step by step with human approval at the core:

### Added
- **Core (Step A):** Approval Inbox, activity log, settings, SQLite storage,
  FastAPI backend and web UI. Risk levels: green / yellow / red.
- **Screenshot-to-Task (Step B):** drag-drop, paste (Ctrl+V) or upload a
  screenshot; AI (your own Gemini/OpenAI key) reads Bangla or English and
  proposes the task, date and any promise. Text fallback works without a key.
  The image itself is never stored.
- **Gmail Purchase & Renewal Tracker (Step C):** connect multiple Gmail
  accounts read-only; per-account brief sections plus a combined brief;
  purchase history (what, when, how much, incl. BDT); next renewal dates
  labelled **confirmed** or **estimated**; trial-end and 7/30-day renewal
  alerts; duplicate-mail dedupe; disconnect deletes token and data.
- **Promise Tracker (Step D):** Bangla/English promise detection into the
  Approval Inbox, manual entry, due-soon/overdue warnings, kept-rate stats,
  Bangla/English follow-up drafts (never auto-sent), optional explicit
  Gmail sent-mail scan.
- Docs: 50-tool roadmap, hero-3 spec, per-tool READMEs with setup guides.
- Tests: 23 automated tests across core and the three tools, included.
