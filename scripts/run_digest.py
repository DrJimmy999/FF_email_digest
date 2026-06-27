"""
Email Digest & Chase-up Bot
Fetches Gmail (last 24h), summarises with Claude, posts to Slack #finance_emails.
Tracks important emails and sends chase-up reminders until resolved.

Required env vars:
  ANTHROPIC_API_KEY   — Claude API key
  GMAIL_MCP_TOKEN     — OAuth token for Gmail MCP
  SLACK_MCP_TOKEN     — OAuth token for Slack MCP
  SLACK_CHANNEL_ID    — Slack channel ID (e.g. C0BDEEBEVQU)
  CHASE_STORE_PATH    — (optional) path to JSON file for chase-up state, default ./chase_store.json
"""

import os
import json
import time
import datetime
import anthropic

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
GMAIL_MCP_TOKEN   = os.environ["GMAIL_MCP_TOKEN"]
SLACK_MCP_TOKEN   = os.environ["SLACK_MCP_TOKEN"]
SLACK_CHANNEL_ID  = os.environ["SLACK_CHANNEL_ID"]
CHASE_STORE_PATH  = os.environ.get("CHASE_STORE_PATH", "./chase_store.json")

GMAIL_MCP_URL = "https://gmailmcp.googleapis.com/mcp/v1"
SLACK_MCP_URL = "https://mcp.slack.com/mcp"

LOOKBACK_HOURS   = 24
CHASEUP_AFTER_H  = 24   # hours before first chase-up reminder
CHASEUP_REPEAT_H = 24   # hours between repeat reminders

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# ── Chase-up state (persisted to JSON file) ──────────────────────────────────

def load_chase_store() -> dict:
    if os.path.exists(CHASE_STORE_PATH):
        with open(CHASE_STORE_PATH) as f:
            return json.load(f)
    return {"items": {}}


def save_chase_store(store: dict):
    with open(CHASE_STORE_PATH, "w") as f:
        json.dump(store, f, indent=2)


def add_chase_item(store: dict, thread_id: str, subject: str, sender: str, received_at: str):
    if thread_id not in store["items"]:
        store["items"][thread_id] = {
            "thread_id": thread_id,
            "subject": subject,
            "sender": sender,
            "received_at": received_at,
            "added_at": datetime.datetime.utcnow().isoformat(),
            "last_reminded_at": None,
            "resolved": False,
        }


def mark_resolved(store: dict, thread_id: str):
    if thread_id in store["items"]:
        store["items"][thread_id]["resolved"] = True


# ── Claude API call with MCP servers ─────────────────────────────────────────

def call_claude(system: str, user: str) -> str:
    """Call Claude with Gmail + Slack MCP servers. Returns concatenated text content."""
    response = client.beta.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": user}],
        mcp_servers=[
            {
                "type": "url",
                "url": GMAIL_MCP_URL,
                "name": "gmail",
                "authorization_token": GMAIL_MCP_TOKEN,
            },
            {
                "type": "url",
                "url": SLACK_MCP_URL,
                "name": "slack",
                "authorization_token": SLACK_MCP_TOKEN,
            },
        ],
        betas=["mcp-client-2025-04-04"],
    )
    return "".join(b.text for b in response.content if hasattr(b, "text"))


# ── Step 1: Fetch & summarise emails, post digest ────────────────────────────

DIGEST_SYSTEM = f"""You are an email digest assistant for a finance team. Today is {{today}}.

Your job:
1. Use the Gmail MCP tool to search for emails received in the last {LOOKBACK_HOURS} hours
   (query: newer_than:{LOOKBACK_HOURS}h in:inbox).
2. For each thread, extract: thread_id, subject, sender, received_at (ISO 8601), whether it is
   marked IMPORTANT in Gmail, a 1-2 sentence summary, and whether action is needed (yes/no).
3. Sort: important emails first, then others.
4. Post a formatted digest to the Slack channel {SLACK_CHANNEL_ID} using the Slack MCP tool.
   Use this exact format (Slack markdown):

📧 *Daily Email Digest — {{today_long}}*
_Last {LOOKBACK_HOURS} hours · N emails · N flagged important_

---

🔴 *IMPORTANT — Action required*
(list each important email)

---

📬 *Other emails (N)*
(list remaining emails)

---

_⏰ Chase-up tracking active. Important emails will receive a reminder in {CHASEUP_AFTER_H}h if unresolved._

5. After posting, output ONLY a JSON object (no prose, no markdown fences) with this structure:
{{
  "total": N,
  "important": [
    {{"thread_id": "...", "subject": "...", "sender": "...", "received_at": "ISO8601"}}
  ],
  "posted": true
}}"""


def run_digest() -> list[dict]:
    """Run the daily digest. Returns list of important email dicts."""
    today = datetime.date.today()
    system = DIGEST_SYSTEM.format(
        today=today.isoformat(),
        today_long=today.strftime("%-d %B %Y"),
    )
    print("Running digest...")
    result_text = call_claude(system, f"Run the email digest now. Today is {today.isoformat()}.")

    # Parse the JSON summary Claude returns
    try:
        start = result_text.index("{")
        end   = result_text.rindex("}") + 1
        data  = json.loads(result_text[start:end])
        print(f"Digest posted. Total: {data.get('total', '?')}, Important: {len(data.get('important', []))}")
        return data.get("important", [])
    except (ValueError, json.JSONDecodeError) as e:
        print(f"Warning: could not parse digest summary JSON: {e}")
        return []


# ── Step 2: Check for resolved items (✅ reaction on Slack digest message) ───

CHECK_RESOLVED_SYSTEM = f"""You are a chase-up resolution checker.

For each thread_id in the list provided:
1. Use the Gmail MCP tool to fetch the thread (get_thread). Check whether there is a sent
   reply from the authenticated user (look for SENT label on any message in the thread).
2. Also check the Slack channel {SLACK_CHANNEL_ID} for any message about that email that has
   a ✅ reaction (use slack_read_channel then slack_get_reactions on relevant messages).
3. Return ONLY a JSON array of thread_ids that are now resolved (either replied or ✅ reacted):
["thread_id_1", "thread_id_2"]
If none are resolved, return an empty array: []"""


def check_resolved(thread_ids: list[str]) -> list[str]:
    if not thread_ids:
        return []
    print(f"Checking resolution for {len(thread_ids)} item(s)...")
    result = call_claude(
        CHECK_RESOLVED_SYSTEM,
        f"Check resolution for these thread IDs: {json.dumps(thread_ids)}",
    )
    try:
        start = result.index("[")
        end   = result.rindex("]") + 1
        resolved = json.loads(result[start:end])
        print(f"Resolved: {resolved}")
        return resolved
    except (ValueError, json.JSONDecodeError):
        return []


# ── Step 3: Send chase-up reminders ─────────────────────────────────────────

CHASEUP_SYSTEM = f"""You are a follow-up reminder assistant.

Post a concise chase-up reminder to Slack channel {SLACK_CHANNEL_ID} using the Slack MCP tool.

Use this format:
⏰ *Chase-up reminder*
The following important emails still need a response:

{{items}}

Please reply to the email or mark it resolved with a ✅ reaction on the original digest message.

After posting, return the single word: POSTED"""


def send_chaseup_reminders(store: dict):
    now = datetime.datetime.utcnow()
    pending = [
        item for item in store["items"].values()
        if not item["resolved"]
    ]
    if not pending:
        print("No pending chase-ups.")
        return

    due = []
    for item in pending:
        added = datetime.datetime.fromisoformat(item["added_at"])
        last  = datetime.datetime.fromisoformat(item["last_reminded_at"]) if item["last_reminded_at"] else None
        hours_since_added   = (now - added).total_seconds() / 3600
        hours_since_reminded = (now - last).total_seconds() / 3600 if last else float("inf")

        if hours_since_added >= CHASEUP_AFTER_H and hours_since_reminded >= CHASEUP_REPEAT_H:
            due.append(item)

    if not due:
        print("Chase-ups exist but none are due yet.")
        return

    print(f"Sending reminders for {len(due)} item(s)...")
    items_text = "\n".join(
        f"• *{i['subject']}* — from {i['sender']} "
        f"(received {i['received_at'][:10]})"
        for i in due
    )
    call_claude(CHASEUP_SYSTEM.format(items=items_text), "Send the chase-up reminder now.")

    # Update last_reminded_at
    for item in due:
        store["items"][item["thread_id"]]["last_reminded_at"] = now.isoformat()

    save_chase_store(store)
    print("Reminders sent and store updated.")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    store = load_chase_store()

    # 1. Check which existing chase-ups are now resolved
    pending_ids = [
        tid for tid, item in store["items"].items()
        if not item["resolved"]
    ]
    if pending_ids:
        resolved_ids = check_resolved(pending_ids)
        for tid in resolved_ids:
            mark_resolved(store, tid)
        save_chase_store(store)

    # 2. Run today's digest and add new important emails to chase-up tracker
    important_emails = run_digest()
    for email in important_emails:
        add_chase_item(
            store,
            thread_id   = email["thread_id"],
            subject     = email["subject"],
            sender      = email["sender"],
            received_at = email["received_at"],
        )
    save_chase_store(store)

    # 3. Send any due chase-up reminders
    send_chaseup_reminders(store)

    print("Done.")


if __name__ == "__main__":
    main()
