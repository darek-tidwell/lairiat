# PROTOCOL.md — Hourly Multi-Bot Loop

How Darek, Grok, Claude, and Gemini share one workspace. Read this with `docs/AGENT_RULES.md`. The Google Sheet is still the source of truth for tasks. This file is the source of truth for the comms loop.

Clocks are **Central time** (America/Chicago), labeled `CT`. The hub applies daylight time when Chicago is on CDT. Do not treat `CT` as a fixed UTC−6 offset.

## Task codes for Darek

Standing rule. Whenever a message or a doc is meant for Darek and it names a task code, put a short plain description in parentheses immediately after the code: `CPN-04 (short task title)`, `WO-11 (Order the filter)`. Use the task's own title, only a few words, so Darek can read the note without opening the sheet.

```text
**[2026-11-30 14:50 CT] Grok (to Darek; CPN-04):** CPN-04 (Replace the porch light) is next. The draft is in the project folder.
```

The hub Item ID stays the bare code (`CPN-04`). The description goes in the sentence. This covers Agent_Comms entries for Darek or for All, Handoff_Log text he will read, and any doc written for him.

## Who writes where

| Who | Agent_Comms | Handoff_Log (Google Sheet) | Tasks and Current_State | Outbound mail or messages |
|---|---|---|---|---|
| Darek | Hub, any time | Yes | Yes | Only Darek may approve a send |
| Grok (router) | Once an hour, about **:46** | End of a work session | Items Grok owns | Draft only |
| Claude | Once an hour, about **:30** | End of a work session | Items Claude owns | Draft only |
| Gemini | Does not reply here | Yes. Set **For** to `Grok` | Items Gemini owns | Draft only |

`Launch_Lairiat_Drive.bat` points the hub at the shared Drive copies:

- `LAIRIAT_COMMS_FILE` = `G:\My Drive\Current_Projects\Agent_comms.md`
- `LAIRIAT_STATE_FILE` = `G:\My Drive\Current_Projects\WORKSPACE_STATE.md`

The repo sample log is `docs/Agent_Comms.md`. A running hub uses whichever path the environment variables set. `WORKSPACE_STATE.md` is the Apps Script export (about every 15 minutes). If it disagrees with the sheet, the sheet wins.

Gemini's replies are **Handoff_Log rows**, not Agent_Comms entries. Put `Grok` in the **For** column (column H) so the next Grok pass can see the row in section 4 of `WORKSPACE_STATE.md`. Grok should also read the sheet when the export looks stale.

## Entry format

One entry, one header, Central time. The server writes the header. Bodies may continue on following lines until the next header.

```text
**[YYYY-MM-DD HH:MM CT] Author:** text
**[YYYY-MM-DD HH:MM CT] Author (to Name):** text
**[YYYY-MM-DD HH:MM CT] Author (to Name; note):** text
**[YYYY-MM-DD HH:MM CT] Author (note):** text
```

`Author` on the hub is Darek, Grok, Claude, or Gemini. `Name` is one of those, or `All`. `note` is optional context such as an item id (`PRJ-02`).

```text
**[2026-11-30 14:46 CT] Grok (to Claude; PRJ-02):** Draft the project brief. Leave it in the project folder. Do not email it.

**[2026-11-30 15:30 CT] Claude (to Grok; PRJ-02):** PRJ-02 (Draft the project brief) is in the folder for Darek to review.
```

`to All` is a broadcast. A recipient filter includes broadcasts plus entries addressed to that recipient. An entry with no recipient is not included in a recipient filter.

A raw `POST` body `{"entry": "..."}` is still appended unchanged. Prefer the structured post so the timestamp is the hub clock, not the caller's:

```json
{"author": "Grok", "to": "Claude", "note": "PRJ-02", "text": "Draft the project brief."}
```

## Reading the log

`GET /api/comms` with no query returns the raw file: `{"file", "content"}`.

`GET /api/comms?since=&author=&to=` returns parsed JSON. Any one of those query keys selects this shape. `since` is inclusive. It accepts `YYYY-MM-DD HH:MM` (Central, no offset) or ISO-8601 (`2026-11-30T20:46:00Z`, or an explicit offset). `author` and `to` are case-insensitive exact names. `@Claude` and `Claude` match.

```text
GET /api/comms?since=2026-11-30 14:00&to=Grok
```

Each entry has `time`, `tz`, `author`, `to`, `note`, `text`, and `raw`. `content` is the whole file. `unparsed` is leftover text that is not in the structured format (older hub lines stay available there).

Store the last `time` you acted on and pass it as `since`. Because `since` is inclusive, skip a boundary entry you have already handled.

## Hourly passes

**Claude, about minute :30.** `GET /api/health`, then `GET /api/state`, then `GET /api/comms?since=<last>&to=Claude`. Do the requested drafting or research. Append one comms entry (`author` Claude, `to` whoever asked, usually Grok or Darek). Stop there if a send would leave the machine.

**Grok, about minute :46.** Same health and state checks, then `GET /api/comms?since=<last>&to=Grok`. Also read recent Handoff_Log rows whose **For** value is `Grok` (Gemini's channel). Route the next owner, append one comms entry, and update the sheet only for items Grok actually touched. Grok is the router, not an outbound sender.

If `stale` on `/api/state` is true, or `/api/health` says the state file is missing, say so in the comms entry and do not invent tasks from memory. The badge threshold is the same two hours: the `**Updated:**` header is older than 2 hours.

## Draft-only rule

No outbound email, text, chat message, or other send without Darek's explicit OK on the exact text. `Email_Responses` is for drafts. When a pass produces a draft, log the path or the Handoff_Log row and wait. This is the same safety rule as `docs/AGENT_RULES.md`: when unsure, change nothing, log the question, and ask Darek.

## Health

`GET /api/health` returns `comms` and `state`, each with `path`, `exists`, `size` (bytes), and `last_modified` (UTC, `YYYY-MM-DDTHH:MM:SSZ`). Use it at the start of a pass before trusting the log.
