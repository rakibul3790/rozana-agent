# Screenshot-to-Task

**Status: ✅ Ready (Step B).**

Drop, paste or upload a screenshot (chat, bill, notice, anything). Rozana
reads it in Bangla or English with your own AI API key (Gemini or OpenAI
vision), works out the task, date and people involved, and proposes it in the
Approval Inbox. Nothing is added until you approve. Promises found in
screenshots also create a Promise Tracker proposal.

- The image itself is **not stored** — only the extracted text, inside the
  proposal, so you can verify what the AI read.
- Ambiguous dates trigger a clarification question instead of a silent guess.
- No API key? Paste the screenshot's text: the built-in Bangla/English
  heuristic extracts task, date (today/tomorrow/weekday, আজ/আগামীকাল/শুক্রবার)
  and promises.

## Setup

```bash
cp .env.example .env   # add ROZANA_AI_API_KEY, choose provider/model
uvicorn app.main:app --reload
```

API: `POST /api/screenshot` (multipart image), `POST /api/screenshot/text`
(JSON `{"text": "..."}`). Both return the extraction plus created proposals.
