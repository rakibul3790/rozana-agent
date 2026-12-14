# Rozana Agent

**Nothing slips — your tasks, your money, your promises.**

Rozana is an open-source AI automation agent for daily tasks, with human
approval. The AI does the work, you approve the important steps, and your data
stays on your own machine.

> *Rozana* means "daily / everyday" — this agent is for the small, boring,
> easy-to-forget things that fill every day.

## The first three tools

| Tool | What it does | Status |
|---|---|---|
| 📸 **Screenshot-to-Task** | Drop a screenshot; Rozana reads it and proposes the task, date and reminder | ✅ Ready (Step B) |
| 🧾 **Gmail Purchase & Renewal Tracker** | Connect multiple Gmail accounts; see every purchase (what, when, how much) and the next subscription renewal date — per account and combined | ✅ Ready (Step C) |
| 🤝 **Promise Tracker** | Promises from screenshots and email, remembered and flagged before they break | Step D — planned |

The long-term roadmap is **50 daily-task automations** in 10 categories.
See [docs/ROADMAP_50_TOOLS.md](docs/ROADMAP_50_TOOLS.md) and the detailed
spec for the first three tools in [docs/SPEC_HERO_3.md](docs/SPEC_HERO_3.md).

## How it works

Every automation follows the same loop:

```
Trigger -> Understand -> Propose -> Approve -> Act -> Log
```

Risk levels decide what needs your approval:

- 🟢 **Green** — summaries, lists, reminders: Rozana may do it and logs it
- 🟡 **Yellow** — calendar events, drafts, file moves: needs your approval
- 🔴 **Red** — sending messages, deleting files, anything with money: never automatic

## Quick start

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 — you will see the **Approval Inbox**.

**Screenshot-to-Task:** copy `.env.example` to `.env`, add your own AI API key
(Gemini or OpenAI), then drop, paste or upload a screenshot. Rozana reads it in
Bangla or English and proposes the task for your approval. The image itself is
not stored. No API key? Paste the screenshot's text instead — the built-in
Bangla/English fallback still extracts the task, date and promise.

**Gmail Purchase & Renewal Tracker:** connect one or more Gmail accounts
(read-only) and see every purchase and the next renewal date — a separate
section per email, plus a combined brief. Setup takes a few minutes with your
own Google Cloud OAuth client; see
[automations/gmail_purchase_renewal/README.md](automations/gmail_purchase_renewal/README.md).
No Google setup yet? Click **Load demo data** to try it.

Your data lives in a local SQLite file (`rozana.db`). AI API keys come from
environment variables (see `.env.example`) and are never stored in the database.

## Project structure

```
rozana-agent/
├── app/            # Core: approval inbox, log, settings, web UI
├── automations/    # One folder per automation tool
├── docs/           # Roadmap (50 tools) and specs
└── tests/
```

## Safety rules

- Gmail access is **read-only**; Rozana never sends or deletes mail
- Rozana never cancels subscriptions or makes payments — it only reminds you
- Renewal dates found in mail are marked **confirmed**; dates calculated from
  a billing cycle are marked **estimated** — never presented as certain
- Every action is logged, and proposals can be rejected with one click

## License

MIT
