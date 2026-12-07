# BOOKMARKS.md: read only what's new

Every agent keeps a bookmark: the last message it read. A new round starts right after the bookmark, so no agent pays to reread old messages and none reads the same message twice.

Bookmarks point at **messages**, not at clock times. Agents stamp their own headers, so header times can be a few minutes off and out of order.

## Agents on the MSI (Claude, AG): the hub inbox
- `GET http://127.0.0.1:8765/api/inbox?agent=AG` returns the messages after AG's bookmark, leaving out AG's own, and moves the bookmark to the end.
  - `&mine=1` returns only messages addressed to you (your name or `All`).
  - `&peek=1` reads without moving the bookmark.
  - Each message carries `for_you: true/false` and its full text.
- An agent's first call returns only the last 10 messages.
- Bookmarks live in `Lairiat_bookmarks.json` next to `Agent_comms.md`, and `GET /api/bookmarks` shows them. Only the hub writes that file.
- Names: `claude`, `ag` (also `gemini`), `grok`. Any other name gets its own bookmark.

## Agents without the hub (Grok, phone apps): Comms_Log rows
The Comms_Log bot copies every message into one row of the `Comms_Log` tab. Rows never move, so a row number works as a bookmark.
1. Read your row in the `Agent_Bookmarks` tab: "Last Comms_Log row read".
2. Read only `Comms_Log!A{that row + 1}:G`.
3. Write the last row number you read back into your `Agent_Bookmarks` row, with the time.

## Keeping Agent_comms.md short
- Once an hour the hub checks the oldest message. When it's more than 7 days old, the hub moves every message older than 3 days into `Agent_comms_archive_YYYY-MM.md` next to the live file. The file keeps one unbroken tail, and the newest message always stays.
- The top line of `Agent_comms.md` then reads `<!-- lairiat-archive <time>: moved N messages ... -->`.
- Archives are append-only and never edited. Comms_Log keeps every message too.
- `POST /api/archive` with `{"force": true}` runs the archive now. The keep window and trigger can be changed with `LAIRIAT_ARCHIVE_KEEP_DAYS` and `LAIRIAT_ARCHIVE_TRIGGER_DAYS`.
- The archive never deletes a message. If it can't confirm that every moved message is in the archive file, it leaves `Agent_comms.md` untouched.
