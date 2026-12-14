# Gmail Purchase & Renewal Tracker

**Status: ✅ Ready (Step C).**

Connect one or more Gmail accounts (read-only). Rozana finds purchase,
receipt and subscription mail and shows:

- what was bought, on which day, from whom, and for how much
- each subscription's next renewal date and amount
  (**confirmed** when stated in the mail, **estimated** when calculated
  from the billing cycle — always labelled)
- trial end dates and upcoming-renewal alerts (7 days and 30 days)
- a **separate brief section per email account**, plus one **combined brief**
- monthly subscription totals per currency (currencies are never mixed)

## Safety rules

- Gmail scope is **read-only** (`gmail.readonly`); Rozana cannot send,
  delete or modify mail.
- Only purchase-related mail is searched for and read.
- Rozana never cancels subscriptions and never makes payments — it only
  reminds you in time.
- Refresh tokens live in `data/gmail_tokens.json` on your machine
  (owner-only permissions, git-ignored). Disconnecting an account deletes
  its token and all its stored records.
- Duplicate mails about the same purchase (order + receipt + shipping)
  are counted once.

## Easiest: Rozana Connect (no setup)

Self-hosting locally? Just click **Connect with Google**. If you have not
configured your own Google OAuth client, Rozana sends you to the Rozana
Connect broker (rozana.pebion.com) to choose your account, then hands the
tokens back to your machine through a one-time claim code. Your mail and
tokens stay on your machine; the broker never reads your email. Set
`ROZANA_CONNECT_BROKER` to use a different broker, or configure your own
client below to skip the broker entirely.

## Setup with your own Google client (one time, ~5 minutes)

Rozana is self-hosted, so you use your own Google Cloud OAuth client —
no third party ever sees your mail.

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and
   create a project (any name, e.g. `rozana-agent`).
2. **APIs & Services → Library**: enable the **Gmail API**.
3. **APIs & Services → OAuth consent screen**: choose **External**, fill the
   app name and your email, and add your Gmail addresses as **test users**
   (every account you want to connect).
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   type **Web application**, add this authorized redirect URI:
   `http://127.0.0.1:8000/api/gmail/callback`
5. Copy the client ID and secret into `.env`:
   ```
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/gmail/callback
   ```
6. Start Rozana, click **Connect Gmail account**, approve the read-only
   access, then **Sync now**. Repeat to add more accounts — each appears as
   its own section.

> While the consent screen is in "Testing" mode, Google may expire access
> after 7 days; reconnecting takes a few seconds. Publishing the app in the
> consent screen removes that limit.

## No Google setup yet?

Click **Load demo data** in the UI to see the tracker with sample records
across two demo accounts, or paste a purchase email through
`POST /api/gmail/import`.

## API

- `GET /api/gmail/overview` — combined brief + per-account briefs
- `GET /api/gmail/connect` — Google OAuth URL
- `GET /api/gmail/callback` — OAuth redirect target
- `POST /api/gmail/sync` — sync all connected accounts (or `?email=...`)
- `DELETE /api/gmail/accounts/{email}` — disconnect and delete its data
- `POST /api/gmail/import` — parse one pasted email
- `POST /api/gmail/demo` — seed demo data
