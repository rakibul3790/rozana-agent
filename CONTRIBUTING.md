# Contributing to Rozana Agent

Rozana grows one automation at a time. The roadmap of 50 daily-task
automations lives in [docs/ROADMAP_50_TOOLS.md](docs/ROADMAP_50_TOOLS.md) —
pick one, or propose a new daily task worth automating.

## Ground rules

1. **Human approval first.** Every automation follows
   `Trigger -> Understand -> Propose -> Approve -> Act -> Log`.
   Anything red-risk (sending messages, deleting, money) is never automatic.
2. **Data stays local.** SQLite on the user's machine. API keys and tokens
   come from environment variables / local files, never committed, never
   stored in the database.
3. **Read-only by default.** Email and account access uses the narrowest
   scope that works.
4. **Honest labels.** Estimates are marked estimated; nothing is presented
   as certain when it is not.
5. **Bangla + English.** User-facing detection should handle both where
   practical.

## Adding a tool

- Create `automations/<tool_name>/` with a `README.md` (what, safety rules,
  setup, API) and the implementation.
- Expose endpoints under `/api/<tool>/...` in `app/main.py`.
- Add a UI section in `app/static/index.html`.
- Add tests in `tests/test_<tool>.py` — plain asserts, runnable with
  `python tests/test_<tool>.py`, no network, no real keys.
- Update the README tool table and CHANGELOG.

## Running tests

```bash
for t in tests/test_*.py; do python "$t"; done
```
