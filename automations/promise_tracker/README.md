# Promise Tracker

**Status: ✅ Ready (Step D).**

Promises made in screenshots, email, pasted text, or added manually are
tracked until they are kept:

- **Detection** in Bangla and English ("I will send it tomorrow",
  "আমি আগামীকাল পাঠিয়ে দেবো") — detected promises go to the Approval
  Inbox first; nothing is tracked until you approve.
- **Warnings before they break:** due-soon (2 days) and overdue states,
  sorted so the most urgent is first.
- **Honest stats:** open / due soon / overdue / done and a kept-rate.
- **Follow-up drafts** in Bangla or English when a promise may slip.
  Rozana drafts; it never sends messages for you.
- **Optional Gmail scan:** press the scan button and Rozana reads your
  *sent* mail (read-only, last 90 days) for promises you made. It only
  runs when you ask, and every find becomes a proposal for your approval.

API: `GET/POST /api/promises`, `POST /api/promises/detect`,
`GET /api/promises/stats`, `POST /api/promises/{id}/complete|cancel`,
`POST /api/promises/{id}/followup-draft`,
`POST /api/promises/scan-gmail?email=...`
