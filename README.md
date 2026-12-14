<p align="center">
  <img src="docs/assets/banner.svg" alt="Rozana Agent — Nothing slips: your tasks, your money, your promises" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
  <img src="https://img.shields.io/badge/status-v0.1.0-brightgreen" alt="v0.1.0">
</p>

**Rozana** is an open-source AI automation agent for daily tasks, with
**human approval**. The AI does the work, you approve the important steps,
and your data stays on your own machine.

> *Rozana* means "daily / everyday" — this agent is for the small, boring,
> easy-to-forget things that fill every day: the screenshot you meant to act
> on, the subscription renewing silently, the promise you made in a chat.

## The first three tools

| Tool | What it does | Status |
|---|---|---|
| 📸 **Screenshot-to-Task** | Drop a screenshot; Rozana reads it (Bangla or English) and proposes the task, date, reminder — and any promise inside it | ✅ v0.1 |
| 🧾 **Gmail Purchase & Renewal Tracker** | Connect **multiple Gmail accounts** (read-only); see every purchase — what, when, how much — and the next subscription renewal date. A separate brief per email, plus a combined brief | ✅ v0.1 |
| 🤝 **Promise Tracker** | Promises from screenshots, email or your own note, remembered with due-soon and overdue warnings before they break | ✅ v0.1 |

The long-term roadmap is **50 daily-task automations** in 10 categories:
[docs/ROADMAP_50_TOOLS.md](docs/ROADMAP_50_TOOLS.md). The detailed spec for
the first three tools is in [docs/SPEC_HERO_3.md](docs/SPEC_HERO_3.md).

## How it works

Every automation follows the same loop:

```
Trigger -> Understand -> Propose -> Approve -> Act -> Log
```

Risk levels decide what needs your approval:

- 🟢 **Green** — summaries, lists, reminders: Rozana may do it, and logs it
- 🟡 **Yellow** — calendar events, drafts, file moves: needs your approval
- 🔴 **Red** — sending messages, deleting files, anything with money: **never automatic**

Nothing important happens behind your back. Every detection lands in the
**Approval Inbox** first; one click approves, one click rejects.

## Quick start

```bash
git clone https://github.com/rakibul3790/rozana-agent.git
cd rozana-agent
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

### 2-minute demo (no keys, no setup)

1. Click **Load demo proposals** — sample detections appear in the Approval
   Inbox. Approve one and watch it become a task/promise.
2. In **Screenshot-to-Task**, paste text like
   `আমি আগামীকাল রিপোর্টটা পাঠিয়ে দেবো` ("I will send the report tomorrow")
   — Rozana proposes both a task and a promise.
3. In **Gmail Purchase & Renewal Tracker**, click **Load demo data** — two
   demo accounts appear, each with its own brief, plus a combined brief with
   renewal alerts.
4. In **Promise Tracker**, add a promise due tomorrow — it shows as
   🟡 due soon, with a follow-up draft ready if it slips.

### Real setup

- **Screenshot AI:** copy `.env.example` to `.env` and add your own
  Gemini or OpenAI API key. Without a key, the built-in Bangla/English text
  fallback still extracts tasks, dates and promises. The screenshot image
  itself is never stored.
- **Gmail tracker:** one-time Google Cloud OAuth setup (your own client,
  read-only scope) — step-by-step guide in
  [automations/gmail_purchase_renewal/README.md](automations/gmail_purchase_renewal/README.md).

Your data lives in a local SQLite file (`rozana.db`). API keys come from
environment variables and Gmail tokens from a local owner-only file —
neither is ever stored in the database or committed to git.

## Safety rules

- Gmail access is **read-only**; Rozana never sends or deletes mail
- Rozana never cancels subscriptions or makes payments — it only reminds you
- Renewal dates stated in mail are marked **confirmed**; dates calculated
  from a billing cycle are marked **estimated**, never presented as certain
- Duplicate mails about one purchase are counted once
- Disconnecting a Gmail account deletes its token and all its records
- Follow-up messages are drafted, never sent automatically
- Every action is written to the activity log

## Project structure

```
rozana-agent/
├── app/              # Core: approval inbox, log, settings, web UI
├── automations/
│   ├── screenshot_to_task/
│   ├── gmail_purchase_renewal/
│   └── promise_tracker/
├── docs/             # 50-tool roadmap, hero-3 spec, assets
├── tests/            # 23 automated tests
├── CHANGELOG.md
└── CONTRIBUTING.md
```

## Tests

```bash
for t in tests/test_*.py; do python "$t"; done
```

## Contributing

Pick a tool from the [50-tool roadmap](docs/ROADMAP_50_TOOLS.md) or propose
a new daily task worth automating. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT
