# Email Digest & Chase-up Bot

Fetches Gmail (last 24h), summarises with Claude AI, posts a digest to a Slack channel, and tracks important emails with automatic chase-up reminders.

## What it does

1. **Daily digest** — Runs at 08:00 GST every day. Fetches all inbox emails from the last 24 hours, groups them by importance, summarises each one, and posts a formatted digest to `#finance_emails`.

2. **Chase-up tracking** — Any email Gmail marks as important is added to a tracker. If it has no reply and no ✅ Slack reaction after 24 hours, a reminder is posted to the channel. Repeats every 24 hours until resolved.

3. **Resolution detection** — On each run, the bot checks whether tracked emails have been replied to in Gmail or reacted to with ✅ in Slack, and marks them resolved automatically.

---

## Setup

### 1. Fork / clone this repo

```bash
git clone https://github.com/YOUR_ORG/email-digest.git
cd email-digest
```

### 2. Get your API tokens

| Secret | Where to get it |
|---|---|
| `ANTHROPIC_API_KEY` | https://console.anthropic.com → API Keys |
| `GMAIL_MCP_TOKEN` | OAuth token from Google — see note below |
| `SLACK_MCP_TOKEN` | OAuth token from Slack — see note below |
| `SLACK_CHANNEL_ID` | The channel ID from Slack (e.g. `C0BDEEBEVQU`) |

**Gmail token**: The Gmail MCP server (`gmailmcp.googleapis.com`) uses Google OAuth 2.0. You need a token with `https://www.googleapis.com/auth/gmail.readonly` and `https://www.googleapis.com/auth/gmail.modify` scopes. The easiest way is to connect Gmail in Claude.ai, then use the same Google OAuth credentials via the Google Cloud Console (create an OAuth 2.0 Client ID for a desktop app, run the OAuth flow, and capture the access/refresh token).

**Slack token**: Connect Slack in Claude.ai, or create a Slack App at https://api.slack.com/apps with `channels:read`, `channels:history`, `chat:write`, and `reactions:read` scopes, then install it to your workspace.

### 3. Add GitHub Secrets

Go to your repo → **Settings → Secrets and variables → Actions → New repository secret** and add:

- `ANTHROPIC_API_KEY`
- `GMAIL_MCP_TOKEN`
- `SLACK_MCP_TOKEN`
- `SLACK_CHANNEL_ID`

### 4. Enable GitHub Actions

Push to `main`. GitHub Actions will run the workflow daily at 08:00 GST.

To test immediately: go to **Actions → Daily Email Digest → Run workflow**.

---

## Running locally

```bash
pip install anthropic

export ANTHROPIC_API_KEY=sk-ant-...
export GMAIL_MCP_TOKEN=ya29....
export SLACK_MCP_TOKEN=xoxb-...
export SLACK_CHANNEL_ID=C0BDEEBEVQU

python scripts/run_digest.py
```

---

## Chase-up store

The bot persists chase-up state in `chase_store.json`. In GitHub Actions this is cached between runs using `actions/cache`. You can also commit it to the repo if you prefer explicit version control of the state.

Example structure:
```json
{
  "items": {
    "19efd73fdcab33e9": {
      "thread_id": "19efd73fdcab33e9",
      "subject": "UAEFIU Regulation No. (1) of 2026",
      "sender": "muhammad.bhagat@consultinglimitless.com",
      "received_at": "2026-06-25T06:24:39Z",
      "added_at": "2026-06-26T08:00:00Z",
      "last_reminded_at": null,
      "resolved": false
    }
  }
}
```

---

## Customisation

Edit `scripts/run_digest.py` to change:

| Constant | Default | Description |
|---|---|---|
| `LOOKBACK_HOURS` | `24` | How far back to fetch emails |
| `CHASEUP_AFTER_H` | `24` | Hours before first chase-up reminder |
| `CHASEUP_REPEAT_H` | `24` | Hours between repeat reminders |

To change the schedule, edit the `cron` line in `.github/workflows/daily_digest.yml`. Times are UTC — GST is UTC+4.

| GST time | UTC cron |
|---|---|
| 07:00 | `0 3 * * *` |
| 08:00 | `0 4 * * *` |
| 09:00 | `0 5 * * *` |
